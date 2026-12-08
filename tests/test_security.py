"""Phase 2 security: per-organisation limits and replacing the master key."""

import pytest

pytest.importorskip("sqlalchemy")
from cryptography.fernet import Fernet

from api import crypto, limits, runner
from api import db as dbmod
from api.models import Connection
from tests import test_platform
from tests.test_platform import AUTH, FakeModels, connection, finish, start_run, task_set

client = test_platform.client  # the same fixture: SQLite and the admin token


@pytest.fixture(autouse=True)
def fresh_counters():
    limits.api_calls.hits.clear()
    yield
    limits.api_calls.hits.clear()


def test_runs_going_at_once_are_limited(client, monkeypatch):
    monkeypatch.setenv("ORG_MAX_ACTIVE_RUNS", "1")
    ts, c = task_set(client), connection(client)
    run = start_run(client, ts, [c])
    r = client.post("/api/v1/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [c["id"]]})
    assert r.status_code == 429 and "1 runs queued or running" in r.json()["detail"]
    monkeypatch.setattr(runner, "_ask", FakeModels())
    finish(client, run)
    start_run(client, ts, [c])  # the first one finished, so there is room again


def test_model_requests_per_day_are_limited(client, monkeypatch):
    ts, c = task_set(client), connection(client)  # 6 tasks
    monkeypatch.setenv("ORG_MAX_REQUESTS_PER_DAY", "10")
    monkeypatch.setenv("ORG_MAX_ACTIVE_RUNS", "0")
    start_run(client, ts, [c])  # 6 requests
    r = client.post("/api/v1/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [c["id"]]})
    assert r.status_code == 429 and "4 left of its 10" in r.json()["detail"]


def test_resuming_counts_toward_runs_at_once(client, monkeypatch):
    ts, c = task_set(client), connection(client)
    run = start_run(client, ts, [c])
    client.post(f"/api/v1/runs/{run['id']}/cancel", headers=AUTH)
    monkeypatch.setenv("ORG_MAX_ACTIVE_RUNS", "1")
    start_run(client, ts, [c])
    assert client.post(f"/api/v1/runs/{run['id']}/resume", headers=AUTH).status_code == 429


def test_task_sets_per_day_are_limited(client, monkeypatch):
    monkeypatch.setenv("ORG_MAX_SETS_PER_DAY", "1")
    task_set(client)
    r = client.post("/api/v1/task-sets", headers=AUTH, json={"name": "x", "families": ["charts"], "per_family": 1})
    assert r.status_code == 429


def test_api_calls_per_minute_are_limited_for_tokens_not_the_admin_token(client, monkeypatch):
    monkeypatch.setenv("ORG_API_PER_MINUTE", "3")
    tok = client.post("/api/v1/org/api-tokens", headers=AUTH, json={"name": "ci", "role": "viewer"}).json()["token"]
    bearer = {"Authorization": f"Bearer {tok}"}
    assert [client.get("/api/v1/connections", headers=bearer).status_code for _ in range(4)] == [200, 200, 200, 429]
    over = client.get("/api/v1/connections", headers=bearer)
    assert int(over.headers["retry-after"]) >= 1
    assert client.get("/api/v1/connections", headers=AUTH).status_code == 200  # the emergency token is never locked out


def test_a_limit_of_zero_is_off(monkeypatch):
    monkeypatch.setenv("ORG_MAX_ACTIVE_RUNS", "0")
    assert limits.setting("ORG_MAX_ACTIVE_RUNS") == 0
    monkeypatch.setenv("ORG_MAX_ACTIVE_RUNS", "lots")
    assert limits.setting("ORG_MAX_ACTIVE_RUNS") == limits.DEFAULTS["ORG_MAX_ACTIVE_RUNS"]


def test_the_master_key_can_be_replaced(client, monkeypatch):
    c = connection(client)
    old = __import__("os").environ["VTF_SECRET_KEY"]
    new = Fernet.generate_key().decode()
    monkeypatch.setenv("VTF_SECRET_KEY", new)
    with dbmod.session() as s, pytest.raises(crypto.SecretKeyMissing, match="VTF_PREVIOUS_SECRET_KEYS"):
        runner.model_for(s.get(Connection, c["id"]))
    monkeypatch.setenv("VTF_PREVIOUS_SECRET_KEYS", old)
    with dbmod.session() as s:
        assert runner.model_for(s.get(Connection, c["id"])).key == "sk-secret-1234"  # old keys still decrypt
    assert crypto.rotate_all() == (1, 0)
    monkeypatch.delenv("VTF_PREVIOUS_SECRET_KEYS")
    with dbmod.session() as s:
        assert runner.model_for(s.get(Connection, c["id"])).key == "sk-secret-1234"  # now on the new key alone
