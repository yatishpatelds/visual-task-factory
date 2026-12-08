"""Phase 3 statistics: confidence intervals, and runs that ask each task
several times."""

import csv
import io

import pytest

pytest.importorskip("sqlalchemy")
from api import runner
from api.summary import consistency, wilson
from tests import test_platform
from tests.test_platform import AUTH, FakeModels, connection, finish, task_set

client = test_platform.client


@pytest.mark.parametrize(("k", "n", "low", "high"), [
    (11, 12, 0.6461, 0.9851), (0, 10, 0.0, 0.2775), (10, 10, 0.7225, 1.0), (150, 300, 0.4438, 0.5562)])
def test_wilson_intervals(k, n, low, high):
    assert wilson(k, n) == (low, high)


def test_no_data_says_nothing():
    assert wilson(0, 0) == (0.0, 1.0)


class Flaky(FakeModels):
    """Answers right on even-numbered calls only, and records the temperature."""

    def __init__(self):
        super().__init__()
        self.temperatures = []

    def __call__(self, client, model, task, temperature=0):
        out = super().__call__(client, model, task, temperature)
        self.temperatures.append(temperature)
        if len(self.calls) % 2:
            out["reply"] = "Answer: no idea"
        return out


def test_a_run_can_ask_every_task_several_times(client, monkeypatch):
    fake = Flaky()
    monkeypatch.setattr(runner, "_ask", fake)
    ts, c = task_set(client), connection(client)  # 6 tasks, one model
    body = {"task_set_id": ts["id"], "connection_ids": [c["id"]], "repeats": 3, "temperature": None}
    assert client.post("/api/v1/runs/estimate", headers=AUTH, json=body).json()["requests"] == 18
    run = client.post("/api/v1/runs", headers=AUTH, json=body).json()
    assert (run["total"], run["repeats"], run["temperature"]) == (18, 3, None)
    run = finish(client, run)
    assert (run["status"], run["done"]) == ("completed", 18)
    assert len(fake.calls) == 18 and set(fake.temperatures) == {None}

    rows = client.get(f"/api/v1/runs/{run['id']}/results?limit=200", headers=AUTH).json()["items"]
    assert sorted({r["attempt"] for r in rows}) == [0, 1, 2]
    summary = client.get(f"/api/v1/runs/{run['id']}/summary", headers=AUTH).json()
    cons = summary["consistency"]["good-model"]
    assert cons["tasks"] == 6 and cons["any_correct"] == 6 and cons["all_correct"] == 0
    assert cons["same_answer"] == 0  # every task was answered differently across its asks
    exported = list(csv.DictReader(io.StringIO(client.get(f"/api/v1/runs/{run['id']}/export.csv", headers=AUTH).text)))
    assert len(exported) == 18 and {r["attempt"] for r in exported} == {"0", "1", "2"}


def test_one_ask_is_the_default_at_temperature_zero(client, monkeypatch):
    fake = Flaky()
    monkeypatch.setattr(runner, "_ask", fake)
    ts, c = task_set(client), connection(client)
    run = finish(client, test_platform.start_run(client, ts, [c]))
    assert run["repeats"] == 1 and run["temperature"] == 0 and set(fake.temperatures) == {0}
    assert "consistency" not in client.get(f"/api/v1/runs/{run['id']}/summary", headers=AUTH).json()


def test_failed_asks_are_retried_without_repeating_the_good_ones(client, monkeypatch):
    monkeypatch.setattr(runner, "_ask", FakeModels(fail=lambda n, model: n % 5 == 0))
    ts, c = task_set(client), connection(client)
    run = client.post("/api/v1/runs", headers=AUTH,
                      json={"task_set_id": ts["id"], "connection_ids": [c["id"]], "repeats": 2}).json()
    run = finish(client, run)
    assert run["errors"] == 2  # calls 5 and 10 of 12
    fake = FakeModels()
    monkeypatch.setattr(runner, "_ask", fake)
    client.post(f"/api/v1/runs/{run['id']}/retry-errors", headers=AUTH)
    run = finish(client, run)
    assert (run["done"], run["errors"], len(fake.calls)) == (12, 0, 2)


def test_repeats_count_toward_the_daily_limit(client, monkeypatch):
    ts, c = task_set(client), connection(client)
    monkeypatch.setenv("ORG_MAX_REQUESTS_PER_DAY", "10")
    r = client.post("/api/v1/runs", headers=AUTH,
                    json={"task_set_id": ts["id"], "connection_ids": [c["id"]], "repeats": 2})
    assert r.status_code == 429  # 6 tasks x 2 asks = 12


def test_consistency_counts_majorities_and_agreement():
    rows = [{"model": "m", "family": "charts", "task_index": 0, "correct": c, "parsed": p, "error": None}
            for c, p in ((True, 5), (True, 5), (False, 4))]
    rows += [{"model": "m", "family": "charts", "task_index": 1, "correct": True, "parsed": "x", "error": None}] * 3
    assert consistency(rows) == {"m": {"tasks": 2, "all_correct": 1, "any_correct": 2, "majority_correct": 2,
                                       "same_answer": 1}}
