"""Scheduled runs and webhooks."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")
from api import automation, runner, worker
from api.db import session, utcnow
from api.models import Schedule, WebhookDelivery
from tests import test_platform
from tests.test_platform import AUTH, FakeModels, connection, task_set

client = test_platform.client
V1 = "/api/v1"


# ------------------------------------------------------------------ timing
@pytest.mark.parametrize(("every", "after", "expected"), [
    ("hour", "2026-12-08 10:20:00", "2026-12-08 10:30:00"),
    ("hour", "2026-12-08 10:30:00", "2026-12-08 11:30:00"),  # exactly at a time: the next one
    ("hour", "2026-12-08 23:45:10", "2026-12-09 00:30:00"),
    ("day", "2026-12-08 02:00:00", "2026-12-08 03:30:00"),
    ("day", "2026-12-08 03:30:00", "2026-12-09 03:30:00"),
    ("day", "2026-12-31 04:00:00", "2027-01-01 03:30:00"),
    ("week", "2026-12-08 12:00:00", "2026-12-11 03:30:00"),  # Tuesday -> Friday (weekday 4)
    ("week", "2026-12-11 03:30:00", "2026-12-18 03:30:00"),
    ("week", "2026-12-11 03:29:59", "2026-12-11 03:30:00"),
])
def test_next_time(every, after, expected):
    t = automation.next_time(every, 30, 3, 4, datetime.fromisoformat(after))
    assert t == datetime.fromisoformat(expected)


# --------------------------------------------------------------- helpers
class Hooks:
    """Stands in for the webhook receiver: records every request, answers `code`."""

    def __init__(self, code=200):
        self.calls, self.code = [], code

    def __call__(self, url, body, headers):
        self.calls.append({"url": url, "body": json.loads(body), "headers": headers, "raw": body})
        return (self.code() if callable(self.code) else self.code), "ok"


def setup(client, monkeypatch, models=None, per_family=4):
    monkeypatch.setattr(runner, "_ask", models or FakeModels())
    hooks = Hooks()
    monkeypatch.setattr(automation, "post", hooks)
    conn = connection(client)
    ts = task_set(client, families=["charts"], per_family=per_family)
    return conn, ts, hooks


def due(schedule_id):
    """Make a schedule due now, start it, and let the worker carry out the run."""
    with session() as s:
        s.get(Schedule, schedule_id).next_run_at = utcnow() - timedelta(minutes=1)
        s.commit()
    assert automation.tick_schedules() == 1
    while worker.run_once():
        pass


def hook(client, **body):
    r = client.post(f"{V1}/webhooks", headers=AUTH, json={
        "name": "CI", "url": "https://hooks.example.com/vtf", "events": ["run.finished"], **body})
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------- schedules
def test_a_schedule_starts_runs_at_its_times(client, monkeypatch):
    conn, ts, _ = setup(client, monkeypatch)
    r = client.post(f"{V1}/schedules", headers=AUTH, json={
        "name": "Nightly", "task_set_id": ts["id"], "connection_ids": [conn["id"]], "every": "day",
        "hour": 3, "minute": 15})
    assert r.status_code == 201, r.text
    sc = r.json()
    assert sc["when"] == "every day at 03:15 UTC"
    nxt = datetime.fromisoformat(sc["next_run_at"].rstrip("Z"))
    assert (nxt.hour, nxt.minute) == (3, 15) and nxt > utcnow()
    assert automation.tick_schedules() == 0  # not due yet

    due(sc["id"])
    sc = client.get(f"{V1}/schedules/{sc['id']}", headers=AUTH).json()
    run = sc["last_run"]
    assert run["status"] == "completed" and run["schedule_id"] == sc["id"] and run["name"].startswith("Nightly · ")
    assert datetime.fromisoformat(sc["next_run_at"].rstrip("Z")) > utcnow()  # moved on
    assert any(e["action"] == "run.started" and e["actor"] == f"schedule #{sc['id']}"
               for e in client.get(f"{V1}/org/audit", headers=AUTH).json()["items"])


def test_a_start_is_skipped_while_the_previous_run_goes(client, monkeypatch):
    conn, ts, _ = setup(client, monkeypatch)
    sc = client.post(f"{V1}/schedules", headers=AUTH, json={
        "name": "Hourly", "task_set_id": ts["id"], "connection_ids": [conn["id"]], "every": "hour"}).json()
    first = client.post(f"{V1}/schedules/{sc['id']}/run-now", headers=AUTH)
    assert first.status_code == 200
    second = client.post(f"{V1}/schedules/{sc['id']}/run-now", headers=AUTH)  # the first is still queued
    assert second.status_code == 409 and "still queued" in second.json()["detail"]
    while worker.run_once():
        pass
    assert client.post(f"{V1}/schedules/{sc['id']}/run-now", headers=AUTH).status_code == 200


def test_a_start_over_the_limit_is_skipped_with_the_reason(client, monkeypatch):
    conn, ts, _ = setup(client, monkeypatch)
    monkeypatch.setenv("ORG_MAX_REQUESTS_PER_DAY", "5")
    sc = client.post(f"{V1}/schedules", headers=AUTH, json={
        "name": "Big", "task_set_id": ts["id"], "connection_ids": [conn["id"]], "repeats": 2}).json()
    due(sc["id"])
    sc = client.get(f"{V1}/schedules/{sc['id']}", headers=AUTH).json()
    assert sc["last_run"] is None and "model requests" in sc["last_error"]


def test_schedules_can_be_paused_changed_and_removed(client, monkeypatch):
    conn, ts, _ = setup(client, monkeypatch)
    sc = client.post(f"{V1}/schedules", headers=AUTH, json={
        "name": "Weekly", "task_set_id": ts["id"], "connection_ids": [conn["id"]], "every": "week",
        "weekday": 0, "hour": 6}).json()
    assert sc["when"] == "every Monday at 06:00 UTC"
    sc = client.patch(f"{V1}/schedules/{sc['id']}", headers=AUTH, json={"enabled": False}).json()
    assert sc["enabled"] is False and sc["next_run_at"] is None
    due_paused = automation.tick_schedules(now=utcnow() + timedelta(days=8))
    assert due_paused == 0
    sc = client.patch(f"{V1}/schedules/{sc['id']}", headers=AUTH,
                      json={"enabled": True, "min_accuracy": 0.8, "every": "hour", "minute": 5}).json()
    assert sc["when"] == "every hour at :05" and sc["min_accuracy"] == 0.8
    assert client.patch(f"{V1}/schedules/{sc['id']}", headers=AUTH, json={"min_accuracy": None}).json()[
        "min_accuracy"] is None
    assert client.post(f"{V1}/schedules", headers=AUTH, json={
        "name": "x", "task_set_id": ts["id"], "connection_ids": [conn["id"]], "every": "month"}).status_code == 422
    assert client.delete(f"{V1}/schedules/{sc['id']}", headers=AUTH).status_code == 204
    assert client.get(f"{V1}/schedules", headers=AUTH).json() == []


def test_a_scheduled_run_is_checked_against_the_previous_one(client, monkeypatch):
    class Slipping(FakeModels):
        wrong: frozenset = frozenset()

        def __call__(self, client, model, task, temperature=0):
            out = super().__call__(client, model, task, temperature)
            if task.task_id in self.wrong:
                out["reply"] = "Answer: no idea"
            return out

    fake = Slipping()
    conn, ts, hooks = setup(client, monkeypatch, models=fake, per_family=10)
    hook(client, events=["run.finished", "run.checks_failed"])
    sc = client.post(f"{V1}/schedules", headers=AUTH, json={
        "name": "Guard", "task_set_id": ts["id"], "connection_ids": [conn["id"]],
        "min_accuracy": 0.5, "max_drop": 0.1}).json()

    due(sc["id"])
    automation.deliver_due()
    first = client.get(f"{V1}/schedules/{sc['id']}", headers=AUTH).json()["last_run"]
    assert first["checks"]["passed"] is True
    assert [c["body"]["event"] for c in hooks.calls] == ["run.finished"]

    fake.wrong = {f"charts-{i:04d}" for i in range(6)}  # 100% -> 40%
    due(sc["id"])
    automation.deliver_due()
    second = client.get(f"{V1}/schedules/{sc['id']}", headers=AUTH).json()["last_run"]
    checks = {c["name"]: c for c in second["checks"]["checks"]}
    assert second["checks"]["passed"] is False and second["checks"]["baseline_run_id"] == first["id"]
    assert not checks["Accuracy of good-model"]["passed"]
    change = checks["Change of good-model"]
    assert not change["passed"] and "6 tasks worse, 0 better, p=0.0312" in change["detail"]
    events = [c["body"]["event"] for c in hooks.calls]
    assert events == ["run.finished", "run.finished", "run.checks_failed"]
    alert = hooks.calls[-1]["body"]
    assert alert["data"]["run"]["id"] == second["id"] and "failed its checks" in alert["text"]


# ---------------------------------------------------------------- webhooks
def test_a_webhook_gets_signed_events(client, monkeypatch):
    conn, ts, hooks = setup(client, monkeypatch)
    h = hook(client, events=["run.finished", "task_set.finished"])
    secret = h["secret"]
    assert secret.startswith("whsec_") and h["url_hint"] == "https://hooks.example.com/…/vtf"
    listed = client.get(f"{V1}/webhooks", headers=AUTH).json()[0]
    assert "secret" not in listed and "url" not in listed  # shown once

    run = client.post(f"{V1}/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [conn["id"]]}).json()
    while worker.run_once():
        pass
    assert automation.deliver_due() == 1
    call = hooks.calls[0]
    body, headers = call["body"], call["headers"]
    assert body["event"] == headers["X-VTF-Event"] == "run.finished"
    assert body["data"]["run"]["id"] == run["id"] and body["data"]["models"]["good-model"]["accuracy"] == 1.0
    assert body["organisation"]["name"] and str(body["id"]) == headers["X-VTF-Delivery"]
    expected = hmac.new(secret.encode(), f"{headers['X-VTF-Timestamp']}.".encode() + call["raw"],
                        hashlib.sha256).hexdigest()
    assert headers["X-VTF-Signature"] == f"sha256={expected}"
    assert client.get(f"{V1}/webhooks/{h['id']}/deliveries", headers=AUTH).json()[0]["status"] == "delivered"

    # A new task set is an event too; a resumed run is not delivered twice for one finish.
    task_set(client, families=["diagrams"], per_family=1)
    automation.deliver_due()
    assert [c["body"]["event"] for c in hooks.calls] == ["run.finished", "task_set.finished"]
    assert automation.deliver_due() == 0


def test_failed_deliveries_are_retried_then_given_up(client, monkeypatch):
    conn, ts, hooks = setup(client, monkeypatch)
    hooks.code = 500
    h = hook(client)
    client.post(f"{V1}/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [conn["id"]]})
    while worker.run_once():
        pass
    for n in range(len(automation.RETRY_AFTER) + 1):
        with session() as s:  # jump to the next attempt's time
            for d in s.query(WebhookDelivery):
                d.next_attempt_at = utcnow() - timedelta(seconds=1)
            s.commit()
        assert automation.deliver_due() == 1, n
    d = client.get(f"{V1}/webhooks/{h['id']}/deliveries", headers=AUTH).json()[0]
    assert d["status"] == "failed" and d["attempts"] == 6 and d["error"].startswith("HTTP 500")
    assert len({c["headers"]["X-VTF-Delivery"] for c in hooks.calls}) == 1  # the same delivery each time
    assert client.get(f"{V1}/webhooks", headers=AUTH).json()[0]["last_status"] == "failed"

    hooks.code = 204
    client.post(f"{V1}/webhooks/{h['id']}/deliveries/{d['id']}/retry", headers=AUTH)
    automation.deliver_due()
    assert client.get(f"{V1}/webhooks/{h['id']}/deliveries", headers=AUTH).json()[0]["status"] == "delivered"


def test_webhook_test_slack_format_and_secret_rotation(client, monkeypatch):
    _, _, hooks = setup(client, monkeypatch)
    h = hook(client, format="slack", url="https://hooks.slack.example/services/T0/B0/xyz")
    r = client.post(f"{V1}/webhooks/{h['id']}/test", headers=AUTH).json()
    assert r == {"ok": True, "response_code": 200, "error": None}
    assert set(hooks.calls[0]["body"]) == {"text"} and "works" in hooks.calls[0]["body"]["text"]
    new = client.post(f"{V1}/webhooks/{h['id']}/rotate-secret", headers=AUTH).json()["secret"]
    assert new != h["secret"]
    hooks.code = 410
    assert client.post(f"{V1}/webhooks/{h['id']}/test", headers=AUTH).json()["ok"] is False


def test_webhook_addresses_and_events_are_checked(client, monkeypatch):
    monkeypatch.setattr(automation, "post", Hooks())
    bad = [("http://hooks.example.com/x", "https://"), ("https://localhost/x", "localhost"),
           ("https://169.254.169.254/latest", "link-local"), ("ftp://x.example.com", "https://")]
    for url, why in bad:
        r = client.post(f"{V1}/webhooks", headers=AUTH, json={"name": "x", "url": url, "events": ["run.finished"]})
        assert r.status_code == 422 and why in r.text, (url, r.text)
    r = client.post(f"{V1}/webhooks", headers=AUTH, json={"name": "x", "url": "https://h.example.com",
                                                         "events": ["run.exploded"]})
    assert r.status_code == 422
    assert [e["id"] for e in client.get(f"{V1}/webhooks/events", headers=AUTH).json()] == list(automation.EVENTS)


def test_a_delivery_rechecks_the_address(client, monkeypatch):
    from api import netcheck

    conn, ts, hooks = setup(client, monkeypatch)
    h = hook(client)
    client.post(f"{V1}/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [conn["id"]]})
    while worker.run_once():
        pass
    monkeypatch.setattr(netcheck, "_resolve", lambda host: ["10.0.0.5"])  # the name now points inside
    automation.deliver_due()
    assert hooks.calls == []
    d = client.get(f"{V1}/webhooks/{h['id']}/deliveries", headers=AUTH).json()[0]
    assert d["status"] == "pending" and "private" in d["error"]


def test_deleting_the_organisation_removes_schedules_and_webhooks(client, monkeypatch):
    from api import ops
    from api.models import Organization, Webhook

    conn, ts, _ = setup(client, monkeypatch)
    client.post(f"{V1}/schedules", headers=AUTH, json={"name": "n", "task_set_id": ts["id"],
                                                       "connection_ids": [conn["id"]]})
    hook(client)
    client.post(f"{V1}/runs", headers=AUTH, json={"task_set_id": ts["id"], "connection_ids": [conn["id"]]})
    while worker.run_once():
        pass
    with session() as s:
        org = s.query(Organization).one()
        out = ops.purge_org(s, org.id)
        s.commit()
        assert out["schedules"] == 1 and out["webhooks"] == 1
        assert s.query(Schedule).count() == s.query(Webhook).count() == s.query(WebhookDelivery).count() == 0
