"""The HTTP API: tasks, checks, results, and the model step's guards."""

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from api import main


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("ENV_FILE", str(tmp_path / "missing.env"))  # no models configured
    for name in ("MODEL_ROLES", "REASONING_API_KEY", "NON_REASONING_API_KEY", "APP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    main.settings.cache_clear()
    main.configured_models.cache_clear()
    yield TestClient(main.app)
    for cached in (main.settings, main.configured_models):
        getattr(cached, "cache_clear", lambda: None)()  # a test may have replaced it


def test_meta_without_credentials(client):
    m = client.get("/api/meta").json()
    assert [f["id"] for f in m["families"]] == ["charts", "documents", "diagrams", "tables"]
    assert m["ask_enabled"] is False and m["models"] == []


def test_generate_a_task_of_the_chosen_type(client):
    r = client.post("/api/tasks", json={"family": "diagrams", "kind": "graph-degree", "set_seed": 2026})
    assert r.status_code == 200
    t = r.json()
    assert t["kind"] == "graph-degree"
    assert len(t["checks"]) == 5 and all(c["passed"] for c in t["checks"])
    img = client.get(t["image_url"])
    assert img.headers["content-type"] == "image/png" and img.content[:4] == b"\x89PNG"


def test_task_link_is_deterministic(client):
    a = client.get("/api/tasks/charts/2026/1").json()
    b = client.get("/api/tasks/charts/2026/1").json()
    assert a == b and a["id"] == "charts-0001" and a["answer"] == "Mesa"


def test_bad_input_is_refused(client):
    assert client.post("/api/tasks", json={"family": "nope"}).status_code == 404
    assert client.post("/api/tasks", json={"family": "charts", "kind": "invoice-total"}).status_code == 422
    assert client.get("/api/tasks/charts/-1/0").status_code == 422


def test_ask_is_off_without_models(client):
    r = client.post("/api/ask", json={"family": "charts", "set_seed": 2026, "index": 1, "models": ["x"]})
    assert r.status_code == 503


def test_ask_needs_the_password_when_set(client, monkeypatch):
    monkeypatch.setenv("APP_PASSWORD", "secret")
    monkeypatch.setattr(main, "configured_models", lambda: ([(object(), None)], ""))
    main.settings.cache_clear()
    r = client.post("/api/ask", json={"family": "charts", "set_seed": 2026, "index": 1, "models": ["x"]})
    assert r.status_code == 401


def test_limiter():
    lim = main.Limiter()
    assert lim.take("ip", 2, 3) == (True, 1)
    assert lim.take("ip", 2, 3) == (False, 1)
    assert lim.take("other", 3, 3) == (True, 0)


def test_results_match_the_submitted_run(client):
    s = client.get("/api/results/summary").json()
    assert s["tasks"] == 300 and s["replies"] == 600 and s["errors"] == 0
    haiku, sonnet = s["overall"]["claude-haiku-4-5"], s["overall"]["claude-sonnet-5-5"]
    assert (haiku["correct"], haiku["total"]) == (226, 300) and (sonnet["correct"], sonnet["total"]) == (297, 300)
    # 95% Wilson intervals: 226/300 = 75.3% (70.2-79.9%), 297/300 = 99.0% (97.1-99.7%)
    assert (haiku["low"], haiku["high"]) == (0.7016, 0.7987) and (sonnet["low"], sonnet["high"]) == (0.971, 0.9966)
    assert not any(d["factor"] == "label_rotation" for d in s["dials"])
    tasks = client.get("/api/results/tasks").json()
    assert len(tasks) == 300
    assert sum(not t["replies"]["claude-haiku-4-5"]["correct"] for t in tasks) == 74
    assert client.get(tasks[0]["image_url"]).status_code == 200
    assert client.get("/api/results/tasks/..%2F..%2Fpyproject.toml/image.png").status_code == 404


def test_a_hard_task_can_be_generated_and_linked(client):
    t = client.post("/api/tasks", json={"family": "documents", "set_seed": 2026, "profile": "hard"}).json()
    assert t["profile"] == "hard" and t["factors"]["line_items"] >= 12
    assert t["image_url"].endswith("?profile=hard")
    again = client.get(f"/api/tasks/documents/2026/{t['index']}?profile=hard").json()
    assert again["answer"] == t["answer"]
    assert client.get("/api/tasks/documents/2026/1?profile=hard&generator=2").status_code == 422
    assert client.get("/api/tasks/documents/2026/1?profile=extreme").status_code == 422


def test_results_can_be_shown_for_each_frozen_set(client):
    sets = [s["id"] for s in client.get("/api/results/sets").json()]
    assert sets[:2] == ["v1", "v2"]
    v2 = client.get("/api/results/summary?set=v2").json()
    assert v2["tasks"] == 300 and v2["set"] == "v2" and v2["replies"] == 600
    assert "profile" not in {d["factor"] for d in v2["dials"]}
    task = client.get("/api/results/tasks?set=v2").json()[0]
    assert task["image_url"].endswith("?set=v2")
    assert client.get(task["image_url"]).content[:4] == b"\x89PNG"
    assert client.get("/api/results/summary?set=v9").status_code == 404
