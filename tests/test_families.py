"""Every family: tasks rebuild byte for byte, answers follow from the data, and
every generated task passes the deterministic checks."""

import pytest

from vtf.families import FAMILIES
from vtf.generate import build, generate
from vtf.validate import check, validate

SEED = 7


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_same_seed_same_task(family):
    a, b = build(family, SEED, 3), build(family, SEED, 3)
    assert a.image == b.image
    assert a.meta() == b.meta()


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_different_index_different_task(family):
    assert build(family, SEED, 1).image != build(family, SEED, 2).image


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_forty_tasks_pass_every_check(family):
    for i in range(40):
        task = build(family, SEED, i)
        failed = [r for r in check(task, SEED) if not r.passed]
        assert not failed, (task.task_id, task.question, failed)


def test_a_wrong_stored_answer_is_caught():
    task = build("charts", SEED, 0)
    task.answer = "not the answer"
    names = {r.name for r in check(task, SEED) if not r.passed}
    assert "answer_derived_from_data" in names


def test_a_leaked_answer_is_caught():
    task = build("documents", SEED, 0)
    task.answer_type, task.answer = "integer", 7
    task.question = "There are 7 items. How many items are there?"
    names = {r.name for r in check(task, SEED) if not r.passed}
    assert "answer_not_in_question" in names


def test_generate_refuses_to_overwrite_and_validate_reports(tmp_path):
    out = tmp_path / "set"
    generate(out, ["charts", "diagrams"], 3, SEED)
    with pytest.raises(SystemExit):
        generate(out, ["charts"], 1, SEED)
    report = validate(out)
    assert report == {"checked": 6, "passed": 6, "failed": []}
