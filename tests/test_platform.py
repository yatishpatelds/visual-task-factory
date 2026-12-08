"""The client platform: connections, task sets, runs and the worker, on SQLite
with a fake model, so no network is needed."""

import csv
import io
import threading
from datetime import timedelta

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("cryptography")
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from api import db as dbmod
from api import main, runner, worker
from api.models import Base, Connection, Job, RunResult

TOKEN = "test-admin-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'vtf.db'}")
    monkeypatch.setenv("VTF_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("VTF_SECRET_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(runner, "STOP_CHECK_SECONDS", 0.0)
    monkeypatch.setattr(runner, "make_client", lambda model: None)
    dbmod.reset_engine()
    Base.metadata.create_all(dbmod.engine())
    yield TestClient(main.app)
    dbmod.reset_engine()


class FakeModels:
    """Stands in for asking a model: 'good' models answer right, others wrong;
    `fail` makes chosen calls error; `on_call` runs after each call."""

    def __init__(self, fail=lambda n, model: False, on_call=lambda n: None):
        self.calls, self.fail, self.on_call, self.lock = [], fail, on_call, threading.Lock()

    def __call__(self, client, model, task, temperature=0):
        with self.lock:
            self.calls.append((model.name, task.task_id))
            n = len(self.calls)
        self.on_call(n)
        if self.fail(n, model):
            return {"reply": "", "error": "APIConnectionError: boom", "seconds": 0.1, "input_tokens": None,
                    "output_tokens": None, "finish": None}
        reply = f"Answer: {task.answer}" if model.name.startswith("good") else "Answer: no idea"
        return {"reply": reply, "error": None, "seconds": 0.1, "input_tokens": 800, "output_tokens": 5,
                "finish": "stop"}


def connection(client, name="Good", model="good-model", **extra):
    r = client.post("/api/v1/connections", headers=AUTH, json={
        "name": name, "endpoint": "https://gateway.example.com", "model": model, "api_key": "sk-secret-1234",
        **extra})
    assert r.status_code == 201, r.text
    return r.json()


def task_set(client, **body):
    r = client.post("/api/v1/task-sets", headers=AUTH, json={
        "name": "Smoke", "families": ["charts", "documents"], "per_family": 3, "set_seed": 7, **body})
    assert r.status_code == 201, r.text
    while worker.run_once():
        pass
    return client.get(f"/api/v1/task-sets/{r.json()['id']}", headers=AUTH).json()


def start_run(client, ts, conns, **body):
    r = client.post("/api/v1/runs", headers=AUTH, json={
        "task_set_id": ts["id"], "connection_ids": [c["id"] for c in conns], **body})
    assert r.status_code == 201, r.text
    return r.json()


def finish(client, run):
    while worker.run_once():
        pass
    return client.get(f"/api/v1/runs/{run['id']}", headers=AUTH).json()


# ------------------------------------------------------------------- access
def test_the_platform_needs_the_admin_token(client, monkeypatch):
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/me", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/v1/me", headers=AUTH).json()["org"]["name"] == "Default"
    monkeypatch.delenv("VTF_ADMIN_TOKEN")
    assert client.get("/api/v1/me", headers=AUTH).status_code == 401


def test_the_demo_api_stays_open(client):
    assert client.get("/api/health").status_code == 200


# -------------------------------------------------------------- connections
def test_a_key_is_stored_encrypted_and_never_returned(client):
    c = connection(client)
    assert c["key_hint"] == "…1234" and "api_key" not in c and c["endpoint"] == "https://gateway.example.com/v1"
    listed = client.get("/api/v1/connections", headers=AUTH).text
    assert "sk-secret" not in listed
    with dbmod.session() as s:
        row = s.get(Connection, c["id"])
        assert "sk-secret" not in row.key_encrypted
        assert runner.model_for(row).key == "sk-secret-1234"


def test_without_a_secret_key_no_connection_is_saved(client, monkeypatch):
    monkeypatch.delenv("VTF_SECRET_KEY")
    r = client.post("/api/v1/connections", headers=AUTH, json={
        "name": "x", "endpoint": "https://e.example.com/v1", "model": "m", "api_key": "k"})
    assert r.status_code == 503


def test_testing_a_connection_asks_one_known_task(client, monkeypatch):
    monkeypatch.setattr(runner, "_ask", FakeModels())
    c = connection(client)
    r = client.post(f"/api/v1/connections/{c['id']}/test", headers=AUTH).json()
    assert r["ok"] and "correctly" in r["detail"]
    assert client.get("/api/v1/connections", headers=AUTH).json()[0]["last_test_ok"] is True


def test_an_archived_connection_is_hidden_and_unusable(client):
    c = connection(client)
    assert client.delete(f"/api/v1/connections/{c['id']}", headers=AUTH).status_code == 204
    assert client.get("/api/v1/connections", headers=AUTH).json() == []
    ts = task_set(client)
    r = client.post("/api/v1/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [c["id"]]})
    assert r.status_code == 409


# ---------------------------------------------------------------- task sets
def test_a_task_set_is_built_and_checked_by_the_worker(client):
    ts = task_set(client)
    assert ts["status"] == "ready" and ts["tasks"] == 6
    assert ts["checked"] == ts["tasks"] + ts["rejected"]
    page = client.get(f"/api/v1/task-sets/{ts['id']}/tasks", headers=AUTH).json()
    assert page["total"] == 6 and [t["family"] for t in page["items"]] == ["charts"] * 3 + ["documents"] * 3
    img = client.get(page["items"][0]["image_url"])
    assert img.status_code == 200 and img.content[:4] == b"\x89PNG"


def test_a_question_type_filter_keeps_only_those_types(client):
    ts = task_set(client, families=["charts", "diagrams"], kinds=["bar-max", "graph-degree"], per_family=2)
    items = client.get(f"/api/v1/task-sets/{ts['id']}/tasks", headers=AUTH).json()["items"]
    assert sorted(t["kind"] for t in items) == ["bar-max", "bar-max", "graph-degree", "graph-degree"]


def test_unknown_or_mismatched_choices_are_refused(client):
    bad = [{"families": ["maps"]}, {"kinds": ["nope"]}, {"families": ["charts"], "kinds": ["graph-degree"]},
           {"per_family": 0}]
    for body in bad:
        r = client.post("/api/v1/task-sets", headers=AUTH,
                        json={"name": "x", "families": ["charts"], "per_family": 2, **body})
        assert r.status_code == 422, body


def test_a_run_needs_a_ready_set(client):
    c = connection(client)
    r = client.post("/api/v1/task-sets", headers=AUTH, json={"name": "x", "families": ["charts"], "per_family": 2})
    run = client.post("/api/v1/runs", headers=AUTH, json={"task_set_id": r.json()["id"], "connection_ids": [c["id"]]})
    assert run.status_code == 409


# --------------------------------------------------------------------- runs
def test_a_run_asks_every_task_of_every_model_and_grades_it(client, monkeypatch):
    fake = FakeModels()
    monkeypatch.setattr(runner, "_ask", fake)
    good, bad = connection(client), connection(client, "Bad", "bad-model", input_price_per_mtok=1.0,
                                              output_price_per_mtok=5.0)
    ts = task_set(client)
    est = client.post("/api/v1/runs/estimate", headers=AUTH,
                      json={"task_set_id": ts["id"], "connection_ids": [good["id"], bad["id"]]}).json()
    assert est["requests"] == 12 and est["cost"] is None  # one model has no prices
    run = finish(client, start_run(client, ts, [good, bad]))
    assert run["status"] == "completed"
    assert (run["total"], run["done"], run["correct"], run["errors"]) == (12, 12, 6, 0)
    assert run["input_tokens"] == 12 * 800
    assert len(fake.calls) == 12

    s = client.get(f"/api/v1/runs/{run['id']}/summary", headers=AUTH).json()
    assert {m: (c["correct"], c["total"]) for m, c in s["overall"].items()} == {"good-model": (6, 6), "bad-model": (0, 6)}
    assert s["overall"]["good-model"]["low"] == 0.6097 and s["overall"]["bad-model"]["high"] == 0.3903

    wrong = client.get(f"/api/v1/runs/{run['id']}/results?outcome=wrong", headers=AUTH).json()
    assert wrong["total"] == 6 and {x["model"] for x in wrong["items"]} == {"bad-model"}

    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/v1/runs/{run['id']}/export.csv", headers=AUTH).text)))
    assert len(rows) == 12 and {r["correct"] for r in rows} == {"True", "False"}


def test_a_cancelled_run_resumes_without_asking_twice(client, monkeypatch):
    monkeypatch.setattr(runner, "WORKERS", 1)
    run_id = {}

    def cancel_after_four(n):
        if n == 4:
            client.post(f"/api/v1/runs/{run_id['id']}/cancel", headers=AUTH)

    fake = FakeModels(on_call=cancel_after_four)
    monkeypatch.setattr(runner, "_ask", fake)
    c = connection(client)
    ts = task_set(client)
    run = start_run(client, ts, [c])
    run_id["id"] = run["id"]
    run = finish(client, run)
    assert run["status"] == "cancelled" and run["done"] == 4

    assert client.post(f"/api/v1/runs/{run['id']}/resume", headers=AUTH).json()["status"] == "queued"
    run = finish(client, run)
    assert run["status"] == "completed" and run["done"] == 6
    assert len(fake.calls) == len(set(fake.calls)) == 6


def test_a_run_stops_at_its_token_budget(client, monkeypatch):
    monkeypatch.setattr(runner, "WORKERS", 1)
    monkeypatch.setattr(runner, "_ask", FakeModels())
    c = connection(client)
    run = finish(client, start_run(client, task_set(client), [c], max_input_tokens=2400))
    assert run["status"] == "budget_stopped" and run["done"] == 3
    assert client.post(f"/api/v1/runs/{run['id']}/resume", headers=AUTH).status_code == 409
    client.patch(f"/api/v1/runs/{run['id']}", headers=AUTH, json={"max_input_tokens": None})
    client.post(f"/api/v1/runs/{run['id']}/resume", headers=AUTH)
    assert finish(client, run)["status"] == "completed"


def test_failed_requests_count_as_wrong_and_can_be_retried(client, monkeypatch):
    fake = FakeModels(fail=lambda n, model: n <= 2)
    monkeypatch.setattr(runner, "WORKERS", 1)
    monkeypatch.setattr(runner, "_ask", fake)
    c = connection(client)
    run = finish(client, start_run(client, task_set(client), [c]))
    assert (run["status"], run["done"], run["correct"], run["errors"]) == ("completed", 6, 4, 2)
    client.post(f"/api/v1/runs/{run['id']}/retry-errors", headers=AUTH)
    run = finish(client, run)
    assert (run["done"], run["correct"], run["errors"]) == (6, 6, 0)
    assert len(fake.calls) == 8


def test_a_crash_is_retried_and_the_run_resumes(client, monkeypatch):
    monkeypatch.setattr(runner, "WORKERS", 1)

    def crash_once(n):
        if n == 3:
            raise RuntimeError("worker died")

    fake = FakeModels(on_call=crash_once)
    monkeypatch.setattr(runner, "_ask", fake)
    c = connection(client)
    run = finish(client, start_run(client, task_set(client), [c]))
    assert run["status"] == "completed" and run["done"] == 6
    with dbmod.session() as s:
        assert s.query(RunResult).count() == 6
        job = s.query(Job).filter_by(kind="run").one()
        assert (job.status, job.attempts) == ("done", 2)


def test_a_job_whose_worker_went_silent_is_claimed_again(client):
    with dbmod.session() as s:
        s.add(Job(kind="build_set", target_id=1, status="running", attempts=1,
                  heartbeat_at=dbmod.utcnow() - timedelta(minutes=10)))
        s.add(Job(kind="build_set", target_id=2, status="running", attempts=1, heartbeat_at=dbmod.utcnow()))
        s.commit()
    job = worker.claim()
    assert job.target_id == 1 and job.attempts == 2
    assert worker.claim() is None


def test_migrations_build_the_same_schema(tmp_path, monkeypatch):
    pytest.importorskip("alembic")
    from alembic import command
    from alembic.config import Config

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'm.db'}")
    dbmod.reset_engine()
    cfg = Config(str(main.ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(main.ROOT / "api" / "migrations"))
    command.upgrade(cfg, "head")
    command.check(cfg)  # raises if the models and the migrations differ
    dbmod.reset_engine()


def test_a_hard_task_set_rebuilds_by_its_profile(client):
    ts = task_set(client, families=["diagrams"], per_family=2, profile="hard")
    assert ts["status"] == "ready" and ts["profile"] == "hard"
    item = client.get(f"/api/v1/task-sets/{ts['id']}/tasks", headers=AUTH).json()["items"][0]
    assert "profile=hard" in item["image_url"]
    detail = client.get(item["detail_url"]).json()
    assert detail["profile"] == "hard" and detail["factors"]["objects" if "objects" in detail["factors"] else "nodes"] >= 9
    assert all(c["passed"] for c in detail["checks"])
