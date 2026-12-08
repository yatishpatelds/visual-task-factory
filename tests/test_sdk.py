"""The Python client and CI gate (sdk/python), against the real API on SQLite
with fake models."""

import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("sqlalchemy")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sdk" / "python"))

from vtf_client import Client, VTFError
from vtf_client.__main__ import main
from vtf_client.gate import evaluate, mcnemar_p

from api import runner, worker
from api.summary import mcnemar_p as server_mcnemar
from tests import test_platform
from tests.test_platform import TOKEN, FakeModels, connection, task_set

client = test_platform.client


def sdk(http, token=TOKEN):
    """A Client that talks to the test app, and lets the worker work while it waits."""
    def send(method, url, body, headers):
        r = http.request(method, url, content=body, headers=headers)
        return r.status_code, r.content

    def sleep(_seconds):
        while worker.run_once():
            pass
    return Client("http://testserver", token, transport=send, sleep=sleep)


class Worse(FakeModels):
    """good-model answers right, except on the tasks listed in `wrong`."""

    def __init__(self, wrong=()):
        super().__init__()
        self.wrong = set(wrong)

    def __call__(self, client, model, task, temperature=0):
        out = super().__call__(client, model, task, temperature)
        if task.task_id in self.wrong:
            out["reply"] = "Answer: no idea"
        return out


def test_the_client_runs_and_reads_an_evaluation(client, monkeypatch):
    monkeypatch.setattr(runner, "_ask", FakeModels())
    vtf = sdk(client)
    good = connection(client)
    ts = vtf.create_task_set("From the SDK", ["charts"], 4, set_seed=3)
    assert ts["status"] == "ready" and ts["tasks"] == 4
    assert vtf.connection_id("Good") == good["id"] and vtf.task_set_id("From the SDK") == ts["id"]
    assert vtf.estimate(ts["id"], [good["id"]], repeats=2)["requests"] == 8
    run = vtf.wait(vtf.start_run(ts["id"], [good["id"]], "sdk run")["id"], poll=0)
    assert run["status"] == "completed" and run["accuracy"] == 1.0
    assert len(list(vtf.results(run["id"]))) == 4
    assert vtf.export_csv(run["id"]).startswith("task_id,")
    assert vtf.summary(run["id"])["overall"]["good-model"]["correct"] == 4


def test_errors_say_what_went_wrong(client):
    vtf = sdk(client)
    with pytest.raises(VTFError) as e:
        vtf.run(999)
    assert e.value.status == 404
    with pytest.raises(VTFError, match="no connection named"):
        vtf.connection_id("Nope")
    with pytest.raises(VTFError) as e:
        sdk(client, token="wrong").connections()
    assert e.value.status == 401


def test_the_cli_passes_then_fails_on_a_real_drop(client, monkeypatch, tmp_path, capsys):
    fake = Worse()
    monkeypatch.setattr(runner, "_ask", fake)
    vtf = sdk(client)
    connection(client)
    task_set(client, families=["documents"], per_family=12, name="Nightly")
    summary = tmp_path / "summary.md"
    args = ["run", "--task-set", "Nightly", "--connection", "Good", "--min-accuracy", "0.5",
            "--baseline", "previous", "--max-drop", "0.05", "--summary-file", str(summary), "--poll", "0"]

    assert main(args, client=vtf) == 0  # the first run: no baseline yet
    assert "✅ passed" in summary.read_text()

    fake.wrong = {f"documents-{i:04d}" for i in range(6)}  # half now wrong
    out = tmp_path / "report.json"
    assert main([*args, "--json", str(out)], client=vtf) == 1
    report = json.loads(out.read_text())
    assert report["passed"] is False
    m = report["models"][0]
    assert (m["correct"], m["total"], m["baseline"], m["worse"], m["better"]) == (6, 12, 1.0, 6, 0)
    assert m["p"] == 0.0312
    change = next(c for c in report["checks"] if c["name"].startswith("Change"))
    assert not change["passed"] and "unlikely to be chance" in change["detail"]
    assert "| good-model | 50.0% (6/12) |" in capsys.readouterr().out


def test_a_small_drop_can_pass_when_it_could_be_chance(client, monkeypatch):
    fake = Worse()
    monkeypatch.setattr(runner, "_ask", fake)
    vtf = sdk(client)
    connection(client)
    task_set(client, families=["documents"], per_family=10, name="Small")
    base = ["run", "--task-set", "Small", "--connection", "Good", "--poll", "0"]
    assert main(base, client=vtf) == 0
    fake.wrong = {"documents-0000", "documents-0001"}
    gate = [*base, "--baseline", "previous", "--max-drop", "0.05"]
    assert main(gate, client=vtf) == 1  # 100% -> 80%: more than 5 points
    assert main([*gate, "--require-significance"], client=vtf) == 0  # but 2 of 10 could be chance (p=0.5)


def test_check_judges_an_existing_run_and_failed_requests(client, monkeypatch):
    monkeypatch.setattr(runner, "_ask", FakeModels(fail=lambda n, model: n <= 2))
    vtf = sdk(client)
    good = connection(client)
    ts = task_set(client)
    run = vtf.wait(vtf.start_run(ts["id"], [good["id"]])["id"], poll=0)
    assert run["errors"] >= 1
    assert main(["check", str(run["id"]), "--max-errors", "0"], client=vtf) == 1
    assert main(["check", str(run["id"])], client=vtf) == 0
    assert main(["check", "999"], client=vtf) == 2


def test_gate_logic_without_a_server():
    run = {"id": 5, "status": "budget_stopped", "done": 3, "total": 10, "errors": 0, "error": None}
    summary = {"overall": {"m": {"correct": 3, "total": 3, "low": 0.44, "high": 1.0}}}
    r = evaluate(run, summary, min_accuracy=0.9)
    assert not r.passed and r.checks[0].detail == "status budget_stopped"
    assert "❌ failed" in r.markdown("https://vtf.example.com")
    assert "(https://vtf.example.com/console/runs/5)" in r.markdown("https://vtf.example.com")


def test_the_client_and_server_agree_on_the_test():
    for w, b in [(0, 0), (6, 0), (8, 2), (3, 4), (20, 9)]:
        assert mcnemar_p(w, b) == server_mcnemar(w, b)
