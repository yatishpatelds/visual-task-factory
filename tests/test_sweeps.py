"""Controlled difficulty sweeps: one dial stepped through fixed levels on the
same base tasks."""

import pytest

from vtf.generate import build
from vtf.sweeps import STRIDE, SWEEPS
from vtf.validate import check

PAIRED = [i for i, s in SWEEPS.items() if s.paired]


@pytest.mark.parametrize("sweep_id", list(SWEEPS))
def test_each_level_pins_its_dial_and_passes_the_checks(sweep_id):
    sweep = SWEEPS[sweep_id]
    for level, value in enumerate(sweep.values):
        task = build(sweep.family, 2026, level * STRIDE + 1, sweep=sweep_id)
        assert task.factors[sweep.dial] == value
        assert all(task.factors.get(k, v) == v for k, v in sweep.fixed.items() if k in task.factors)
        assert all(r.passed for r in check(task, 2026, sweep=sweep_id)), [r for r in check(task, 2026, sweep=sweep_id)]


@pytest.mark.parametrize("sweep_id", PAIRED)
def test_a_paired_sweep_asks_the_same_question_about_the_same_content(sweep_id):
    sweep = SWEEPS[sweep_id]
    for base in range(4):
        tasks = [build(sweep.family, 99, level * STRIDE + base, sweep=sweep_id) for level in range(len(sweep.values))]
        assert len({(t.question, str(t.answer), repr(t.source)) for t in tasks}) == 1
        assert len({t.image for t in tasks}) == len(tasks)  # but drawn differently


def test_sets_without_a_sweep_are_unchanged():
    # Pins are applied only when a sweep is given: the plain draw is the same object.
    for family in ("charts", "documents", "diagrams"):
        a, b = build(family, 2026, 5), build(family, 2026, 5, sweep=None)
        assert a.meta() == b.meta() and a.image == b.image


def test_bad_sweeps_are_refused():
    with pytest.raises(ValueError, match="is for documents"):
        build("charts", 1, 0, sweep="invoice-blur")
    with pytest.raises(ValueError, match="no level"):
        build("documents", 1, 9 * STRIDE, sweep="invoice-blur")
    with pytest.raises(ValueError, match="unknown sweep"):
        build("documents", 1, 0, sweep="nope")


def test_mcnemar():
    pytest.importorskip("sqlalchemy")
    from api.summary import mcnemar_p
    assert mcnemar_p(0, 0) == 1.0
    assert mcnemar_p(10, 0) == 0.002  # 2 / 2**10
    assert mcnemar_p(5, 5) == 1.0
    assert mcnemar_p(8, 2) == 0.1094


# ------------------------------------------------------------- the platform
pytest.importorskip("sqlalchemy")
from api import runner
from tests import test_platform
from tests.test_platform import AUTH, FakeModels, connection, finish, start_run, task_set

client = test_platform.client


class BlurBlind(FakeModels):
    """Right on sharp invoices, wrong once they are blurred past 1."""

    def __call__(self, client, model, task, temperature=0):
        out = super().__call__(client, model, task, temperature)
        if task.factors.get("blur", 0) > 1:
            out["reply"] = "Answer: no idea"
        return out


def test_a_sweep_set_is_built_level_by_level_and_summarised(client, monkeypatch):
    monkeypatch.setattr(runner, "_ask", BlurBlind())
    ts = task_set(client, families=["documents"], per_family=3, sweep="invoice-blur")
    assert ts["status"] == "ready" and ts["sweep"] == "invoice-blur"
    assert ts["tasks"] == 3 * 4  # every base task at every level

    tasks = client.get(f"/api/v1/task-sets/{ts['id']}/tasks", headers=AUTH).json()["items"]
    bases = {t["index"] % STRIDE for t in tasks}
    assert len(bases) == 3 and {t["index"] // STRIDE for t in tasks} == {0, 1, 2, 3}
    detail = client.get(tasks[-1]["detail_url"]).json()
    assert detail["factors"]["blur"] == 1.5 and detail["sweep"] == "invoice-blur"
    assert all(c["passed"] for c in detail["checks"])
    assert client.get(tasks[-1]["image_url"]).content[:4] == b"\x89PNG"

    run = finish(client, start_run(client, ts, [connection(client)]))
    assert run["status"] == "completed" and run["done"] == 12
    sw = client.get(f"/api/v1/runs/{run['id']}/summary", headers=AUTH).json()["sweep"]
    assert sw["dial"] == "blur" and sw["paired"] is True
    assert [lv["value"] for lv in sw["levels"]] == [0, 0.6, 1.2, 1.5]
    assert [lv["results"]["good-model"]["correct"] for lv in sw["levels"]] == [3, 3, 0, 0]
    assert sw["levels"][0]["results"]["good-model"]["low"] == 0.4385
    assert sw["levels"][2]["vs_first"]["good-model"] == {"pairs": 3, "worse": 3, "better": 0, "p": 0.25}
    assert "vs_first" not in sw["levels"][0]

    results = client.get(f"/api/v1/runs/{run['id']}/results?limit=200", headers=AUTH).json()["items"]
    assert all("sweep=invoice-blur" in x["image_url"] for x in results)
    assert {x["level"] for x in results} == {"blur 0", "blur 0.6", "blur 1.2", "blur 1.5"}
    assert ts["sweep_label"] == "Invoice blur"


def test_a_sweep_must_match_its_family(client):
    r = client.post("/api/v1/task-sets", headers=AUTH, json={
        "name": "x", "families": ["charts"], "per_family": 2, "sweep": "invoice-blur"})
    assert r.status_code == 422 and "documents" in r.text
    r = client.post("/api/v1/task-sets", headers=AUTH, json={
        "name": "x", "families": ["documents"], "per_family": 2, "sweep": "nope"})
    assert r.status_code == 422
    assert client.get("/api/tasks/charts/1/0?sweep=invoice-blur").status_code == 422
    assert client.get(f"/api/tasks/documents/1/{7 * STRIDE}?sweep=invoice-blur").status_code == 422


def test_meta_lists_the_sweeps(client):
    sweeps = {s["id"]: s for s in client.get("/api/meta").json()["sweeps"]}
    assert sweeps["invoice-blur"]["values"] == [0, 0.6, 1.2, 1.5] and sweeps["shape-count"]["paired"] is False
