"""Phase 2 operations: readiness, metrics, error scrubbing, housekeeping, and
deleting an organisation."""

from datetime import timedelta

import pytest

pytest.importorskip("sqlalchemy")
from api import db as dbmod
from api import ops, worker
from api.db import utcnow
from api.models import AuditEvent, Connection, Job, Organization, Run, RunResult, TaskSet, User, UserSession
from tests import test_accounts, test_platform
from tests.test_accounts import CSRF, invite_and_join, setup_owner
from tests.test_platform import AUTH, FakeModels, connection, finish, start_run, task_set

client = test_platform.client  # SQLite and the admin token
app = test_accounts.app  # SQLite, for signed-in people


# ---------------------------------------------------------------- readiness
def test_ready_needs_a_live_worker_and_no_stuck_job(client):
    r = client.get("/api/health/ready")
    assert r.status_code == 503 and "no worker is running" in r.json()["problems"]
    assert r.json()["database"] == "ok"
    ops.beat("host:1")
    r = client.get("/api/health/ready")
    assert r.status_code == 200 and r.json()["workers"] == 1 and r.json()["status"] == "ok"
    with dbmod.session() as s:
        s.add(Job(kind="build_set", target_id=99, created_at=utcnow() - timedelta(minutes=11)))
        s.commit()
    r = client.get("/api/health/ready")
    assert r.status_code == 503 and "jobs have waited over 10 minutes" in r.json()["problems"]
    assert r.json()["queue"]["queued"] == 1


def test_a_silent_worker_is_not_counted(client):
    ops.beat("host:1")
    with dbmod.session() as s:
        s.get(ops.WorkerBeat, "host:1").seen_at = utcnow() - timedelta(minutes=2)
        s.commit()
    assert client.get("/api/health/ready").json()["workers"] == 0
    ops.forget_worker("host:1")


def test_liveness_stays_simple(client):
    assert client.get("/api/health").json() == {"status": "ok"}


# ------------------------------------------------------------------ metrics
def test_metrics_are_off_without_a_token_and_need_it(client, monkeypatch):
    assert client.get("/api/metrics").status_code == 404
    monkeypatch.setenv("METRICS_TOKEN", "m-secret")
    assert client.get("/api/metrics").status_code == 401
    assert client.get("/api/metrics", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_metrics_report_requests_runs_and_jobs(client, monkeypatch):
    monkeypatch.setenv("METRICS_TOKEN", "m-secret")
    monkeypatch.setattr(test_platform.runner, "_ask", FakeModels())
    ts, c = task_set(client), connection(client)
    finish(client, start_run(client, ts, [c]))
    client.get("/api/v1/runs", headers=AUTH)
    text = client.get("/api/metrics", headers={"Authorization": "Bearer m-secret"}).text
    assert 'vtf_http_requests_total{method="GET",route="/api/v1/runs",status="200"}' in text
    assert 'vtf_http_request_seconds_bucket{method="GET",route="/api/v1/runs",le="+Inf"}' in text
    assert 'vtf_runs{status="completed"} 1' in text
    assert "vtf_model_replies_total 6" in text and "vtf_database_up 1" in text
    assert 'vtf_model_tokens_total{direction="input"} 4800' in text


# ----------------------------------------------------------- error scrubbing
def test_errors_leave_without_cookies_auth_or_keys(monkeypatch):
    # Fake values, assembled here so secret scanners do not mistake them for real ones.
    fake_key, fake_token = "sk-" + "x" * 16, "vtf_" + "y" * 12
    monkeypatch.setenv("SMTP_PASSWORD", "mail-password-123")
    event = {"request": {"headers": {"Authorization": f"Bearer {fake_token}", "User-Agent": "x"},
                         "cookies": {"vtf_session": "s"}, "data": {"key": fake_key}},
             "exception": {"values": [{"value": f"failed with {fake_key} and mail-password-123"}]}}
    out = ops.scrub(event)
    assert "cookies" not in out["request"] and "data" not in out["request"]
    assert out["request"]["headers"]["Authorization"] == "[removed]" and out["request"]["headers"]["User-Agent"] == "x"
    assert out["exception"]["values"][0]["value"] == "failed with [removed] and [removed]"


def test_error_tracking_is_off_without_a_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert ops.init_error_tracking("test") is False


# ------------------------------------------------------------- housekeeping
def test_housekeeping_removes_what_is_past_its_time(client, monkeypatch):
    monkeypatch.setattr(test_platform.runner, "_ask", FakeModels())
    ts, c = task_set(client), connection(client)
    old, new = finish(client, start_run(client, ts, [c])), finish(client, start_run(client, ts, [c]))
    long_ago = utcnow() - timedelta(days=40)
    with dbmod.session() as s:
        s.get(Run, old["id"]).finished_at = long_ago
        s.add(AuditEvent(org_id=1, actor="x", action="old.event", created_at=utcnow() - timedelta(days=400)))
        user = User(email="gone@example.com", name="Gone", password_hash="x")
        s.add(user)
        s.flush()
        s.add(UserSession(token_hash="h" * 64, user_id=user.id, org_id=1, expires_at=utcnow() - timedelta(seconds=1)))
        for job in s.query(Job).all():
            job.created_at = long_ago
        s.commit()
    monkeypatch.setenv("RUN_RETENTION_DAYS", "0")
    kept = ops.housekeeping()
    assert kept["runs"] == 0 and kept["audit_events"] == 1 and kept["jobs"] == 3 and kept["sessions"] == 1
    monkeypatch.setenv("RUN_RETENTION_DAYS", "30")
    assert ops.housekeeping()["runs"] == 1
    with dbmod.session() as s:
        assert s.get(Run, old["id"]) is None and s.get(Run, new["id"]) is not None
        assert s.query(RunResult).filter_by(run_id=old["id"]).count() == 0
        assert s.query(AuditEvent).filter_by(action="data.runs_expired").count() == 1


def test_the_worker_beats_and_forgets_itself():
    assert worker.BEAT_SECONDS < ops.WORKER_ALIVE.total_seconds()


# -------------------------------------------------- deleting an organisation
def _delete(c, name, **kw):
    return c.request("DELETE", "/api/v1/org", headers=CSRF, json={"confirm": name}, **kw)


def test_only_an_owner_who_types_the_name_can_delete(app):
    owner = setup_owner(app)
    admin = invite_and_join(owner, app, "ada@example.com", "admin")
    assert _delete(admin, "Acme Labs").status_code == 403
    assert _delete(owner, "acme labs").status_code == 422
    token = {"Authorization": f"Bearer {test_accounts.ADMIN}"}
    assert owner.request("DELETE", "/api/v1/org", headers=token, json={"confirm": "Acme Labs"}).status_code == 403


def test_deleting_removes_everything_the_organisation_owns(app, monkeypatch):
    owner = setup_owner(app)
    lone = invite_and_join(owner, app, "lone@example.com", "member")
    both = invite_and_join(owner, app, "both@example.com", "member")
    # "both" also runs an organisation of their own, which must survive.
    other = both.post("/api/v1/orgs", headers=CSRF, json={"name": "Other Co"}).json()
    monkeypatch.setattr(test_platform.runner, "_ask", FakeModels())
    monkeypatch.setattr(test_platform.runner, "make_client", lambda model: None)
    conn = owner.post("/api/v1/connections", headers=CSRF, json={
        "name": "M", "endpoint": "https://e.example.com", "model": "good-m", "api_key": "sk-secret-1234"}).json()
    ts = owner.post("/api/v1/task-sets", headers=CSRF, json={"name": "S", "families": ["charts"], "per_family": 2}).json()
    while worker.run_once():
        pass
    owner.post("/api/v1/runs", headers=CSRF, json={"task_set_id": ts["id"], "connection_ids": [conn["id"]]}).json()
    assert _delete(owner, "Acme Labs").status_code == 409  # a run is queued
    while worker.run_once():
        pass
    owner.post("/api/v1/org/api-tokens", headers=CSRF, json={"name": "ci", "role": "viewer"})

    r = _delete(owner, "Acme Labs")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["deleted"] == "Acme Labs" and out["runs"] == 1 and out["connections"] == 1
    assert out["accounts"] == 2 and out["signed_out"] is True  # the owner and "lone" were only here

    with dbmod.session() as s:
        assert [o.name for o in s.query(Organization)] == ["Other Co"]
        assert [u.email for u in s.query(User)] == ["both@example.com"]
        for table in (Run, RunResult, TaskSet, Connection):
            assert s.query(table).count() == 0
        gone = s.query(AuditEvent).filter_by(action="org.deleted").one()
        assert gone.org_id is None and "Acme Labs" in gone.target and gone.actor == "owner@example.com"
    assert owner.get("/api/v1/me").status_code == 401 and lone.get("/api/v1/me").status_code == 401
    me = both.get("/api/v1/me").json()  # still signed in, moved to their other organisation
    assert me["org"]["id"] == other["id"]


def test_one_worker_carries_out_several_jobs_at_once_without_taking_one_twice(client):
    import threading

    for name in ("a", "b", "c"):
        client.post("/api/v1/task-sets", headers=AUTH, json={"name": name, "families": ["charts"], "per_family": 2})
    threads = [threading.Thread(target=worker.run_once) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with dbmod.session() as s:
        jobs = s.query(Job).all()
        assert sorted((j.status, j.attempts) for j in jobs) == [("done", 1)] * 3
    assert [t["status"] for t in client.get("/api/v1/task-sets", headers=AUTH).json()] == ["ready"] * 3


def test_worker_health_check_follows_its_heartbeat(client):
    from datetime import timedelta

    from api import ops, worker
    from api.db import session, utcnow
    from api.models import WorkerBeat

    assert not worker.healthy("box")
    ops.beat("box:1")
    assert worker.healthy("box") and not worker.healthy("bo")
    with session() as s:
        s.get(WorkerBeat, "box:1").seen_at = utcnow() - timedelta(minutes=5)
        s.commit()
    assert not worker.healthy("box")
