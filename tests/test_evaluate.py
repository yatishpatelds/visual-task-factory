"""Asking models: resuming a run, retries, and errors that never leak the key."""

import json
from types import SimpleNamespace

import pytest

from vtf import evaluate
from vtf.evaluate import Model, _ask, already_done, models_from_env
from vtf.generate import build


def row(task_id, model, error=None):
    return {"task_id": task_id, "model": model, "reply": "" if error else "7", "error": error, "correct": not error}


def test_no_results_yet(tmp_path):
    assert already_done(tmp_path / "results.jsonl") == set()


def test_failed_requests_are_asked_again(tmp_path):
    results = tmp_path / "results.jsonl"
    rows = [row("charts-0000", "a"), row("charts-0001", "a", error="APITimeoutError: timed out"), row("charts-0001", "b")]
    results.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert already_done(results) == {("charts-0000", "a"), ("charts-0001", "b")}
    # The failed row is gone, so the new reply will be that pair's only row.
    assert [json.loads(line) for line in results.read_text().splitlines()] == [rows[0], rows[2]]


def test_a_file_without_errors_is_left_untouched(tmp_path):
    results = tmp_path / "results.jsonl"
    text = json.dumps(row("charts-0000", "a")) + "\n"
    results.write_text(text)
    already_done(results)
    assert results.read_text() == text


# --- asking a model: replies, retries, and errors that never leak the key ----
MODEL = Model("reasoning", "vision-model", "https://gateway.example/v1", "sk-test-secret-key")


class FakeClient:
    """Stands in for openai.OpenAI: each call takes the next outcome from a list."""

    def __init__(self, *outcomes):
        self.outcomes, self.calls = list(outcomes), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=outcome), finish_reason="stop")],
            usage=SimpleNamespace(prompt_tokens=800, completion_tokens=3))


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(evaluate.time, "sleep", lambda s: None)
    monkeypatch.setattr(evaluate, "_NO_TEMPERATURE", set())


def test_a_reply_is_returned_with_usage():
    client = FakeClient("Mesa")
    out = _ask(client, MODEL, build("charts", 2026, 1))
    assert out["reply"] == "Mesa" and out["error"] is None
    assert (out["input_tokens"], out["output_tokens"], out["finish"]) == (800, 3, "stop")
    sent = client.calls[0]
    assert sent["temperature"] == 0
    assert sent["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_a_transient_failure_is_retried():
    client = FakeClient(TimeoutError("timed out"), "Mesa")
    assert _ask(client, MODEL, build("charts", 2026, 1))["reply"] == "Mesa"
    assert len(client.calls) == 2


def test_a_model_that_refuses_temperature_is_asked_without_it():
    client = FakeClient(ValueError("temperature is not supported for this model"), "Mesa")
    out = _ask(client, MODEL, build("charts", 2026, 1))
    assert out["reply"] == "Mesa"
    assert "temperature" in client.calls[0] and "temperature" not in client.calls[1]


def test_repeated_failure_is_recorded_without_the_key_or_endpoint():
    leak = RuntimeError(f"401 for {MODEL.endpoint} with key {MODEL.key}")
    out = _ask(FakeClient(leak, leak, leak, leak), MODEL, build("charts", 2026, 1))
    assert out["reply"] == "" and out["error"].startswith("RuntimeError")
    assert MODEL.key not in out["error"] and MODEL.endpoint not in out["error"]
    assert "<key>" in out["error"] and "<endpoint>" in out["error"]


def test_models_from_env_reads_roles_and_normalises_endpoints():
    env = {"MODEL_ROLES": "fast", "FAST_ENDPOINT": "https://gw.example/", "FAST_MODEL": "m", "FAST_API_KEY": "k"}
    assert models_from_env(env) == [Model("fast", "m", "https://gw.example/v1", "k")]
    with pytest.raises(SystemExit, match="FAST_API_KEY"):
        models_from_env({**env, "FAST_API_KEY": ""})
