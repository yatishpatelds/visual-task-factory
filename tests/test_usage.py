"""Usage metering: counted once per recorded reply and per built task set,
kept when runs are deleted, reported per organisation, and exported across
organisations only with the admin token."""

import csv
import io
from datetime import date, timedelta

import pytest

pytest.importorskip("sqlalchemy")
from test_platform import AUTH, FakeModels, client, connection, finish, start_run, task_set  # noqa: F401

from api import db as dbmod
from api import ops, runner, usage
from api.models import Organization, UsageDaily


def totals(org_id=1):
    with dbmod.session() as s:
        out = {}
        for row in s.query(UsageDaily).filter_by(org_id=org_id):
            out[row.metric] = out.get(row.metric, 0) + row.quantity
        return out


def test_runs_and_task_sets_are_metered_once(client, monkeypatch):  # noqa: F811
    fake = FakeModels(fail=lambda n, model: n <= 2)
    monkeypatch.setattr(runner, "WORKERS", 1)
    monkeypatch.setattr(runner, "_ask", fake)
    ts = task_set(client)
    assert totals() == {"tasks_checked": ts["checked"], "tasks_built": 6}

    run = finish(client, start_run(client, ts, [connection(client)]))
    assert totals()["model_requests"] == 6 and totals()["model_errors"] == 2
    assert totals()["input_tokens"] == 4 * 800 and totals()["output_tokens"] == 4 * 5

    # Asking the failed tasks again is two more requests, actually sent.
    client.post(f"/api/v1/runs/{run['id']}/retry-errors", headers=AUTH)
    finish(client, run)
    assert totals()["model_requests"] == len(fake.calls) == 8 and totals()["model_errors"] == 2

    # Usage stays when retention deletes the run itself.
    with dbmod.session() as s:
        ops._delete_runs(s, [run["id"]])
        s.commit()
    assert totals()["model_requests"] == 8


def test_a_crash_and_resume_counts_each_reply_once(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(runner, "WORKERS", 1)

    def crash_once(n):
        if n == 3:
            raise RuntimeError("worker died")

    monkeypatch.setattr(runner, "_ask", FakeModels(on_call=crash_once))
    finish(client, start_run(client, task_set(client), [connection(client)]))
    assert totals()["model_requests"] == 6


def test_meter_adds_up_per_day_and_metric(client):  # noqa: F811
    day = date(2026, 3, 4)
    with dbmod.session() as s:
        usage.meter(s, 1, {"model_requests": 2, "input_tokens": 0}, day)
        usage.meter(s, 1, {"model_requests": 3}, day)
        usage.meter(s, 1, {"model_requests": 1}, day + timedelta(days=1))
        s.commit()
        rows = {(r.day, r.metric): r.quantity for r in s.query(UsageDaily)}
    assert rows == {(day, "model_requests"): 5, (day + timedelta(days=1), "model_requests"): 1}


def test_usage_report_and_exports(client):  # noqa: F811
    client.get("/api/v1/me", headers=AUTH)  # creates the first organisation
    today = usage.today()
    last_month = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 3)
    with dbmod.session() as s:
        other = Organization(name="Beta")
        s.add(other)
        s.flush()
        usage.meter(s, 1, {"model_requests": 10, "input_tokens": 500}, today)
        usage.meter(s, 1, {"model_requests": 4}, last_month)
        usage.meter(s, other.id, {"model_requests": 99}, last_month)
        s.commit()
        other_id = other.id

    r = client.get("/api/v1/org/usage?months=3", headers=AUTH).json()
    assert len(r["months"]) == 3 and r["months"][0]["model_requests"] == 10
    assert r["months"][1]["model_requests"] == 4  # never Beta's 99
    assert r["days"] == [{"day": today.isoformat(), **dict.fromkeys(usage.METRICS, 0),
                          "model_requests": 10, "input_tokens": 500}]

    rows = list(csv.DictReader(io.StringIO(client.get(
        f"/api/v1/org/usage.csv?since={last_month}", headers=AUTH).text)))
    assert [(x["day"], x["model_requests"]) for x in rows] == [(str(last_month), "4"), (str(today), "10")]

    month = f"{last_month.year:04d}-{last_month.month:02d}"
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/v1/operator/usage.csv?month={month}",
                                                      headers=AUTH).text)))
    assert {(x["organisation"], x["model_requests"]) for x in rows} == {("Default", "4"), ("Beta", "99")}
    assert client.get("/api/v1/operator/usage.csv?month=2026-13", headers=AUTH).status_code == 422
    assert other_id


def test_operator_export_needs_the_admin_token(client):  # noqa: F811
    client.get("/api/v1/me", headers=AUTH)
    token = client.post("/api/v1/org/api-tokens", headers=AUTH, json={"name": "ci", "role": "admin"}).json()["token"]
    other = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/org/usage", headers=other).status_code == 200
    assert client.get("/api/v1/operator/usage.csv", headers=other).status_code == 403
