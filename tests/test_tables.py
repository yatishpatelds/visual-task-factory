"""The tables family (generator 4)."""

import pytest

from vtf.families import tables
from vtf.generate import build
from vtf.grading import grade
from vtf.validate import check


@pytest.mark.parametrize("profile", ["standard", "hard"])
def test_every_task_passes_its_checks_and_every_question_type_appears(profile):
    kinds = set()
    for i in range(60):
        t = build("tables", 7, i, profile=profile)
        kinds.add(t.kind)
        assert all(r.passed for r in check(t, 7, profile=profile)), (i, [r for r in check(t, 7, profile=profile)])
    assert kinds == {f"table-{q}" for q in tables.QUESTIONS}


def test_answers_come_from_the_data():
    source = {"title": "T", "row_kind": "team", "columns": [{"name": "Members", "decimals": 0},
                                                         {"name": "Avg response (h)", "decimals": 1}],
              "rows": [{"label": "A", "values": [5, 2.5]}, {"label": "B", "values": [12, 1.5]},
                       {"label": "C", "values": [8, 3.0]}]}
    d = tables.derive
    assert d(source, {"q": "cell", "column": "Avg response (h)", "row": "C"}) == 3.0
    assert d(source, {"q": "max", "column": "Members"}) == "B"
    assert d(source, {"q": "min", "column": "Avg response (h)"}) == "B"
    assert d(source, {"q": "above", "column": "Members", "threshold": 6}) == 2
    assert d(source, {"q": "sum", "column": "Members"}) == 25
    assert d(source, {"q": "rows"}) == 3


def test_thresholds_sit_between_values_and_never_give_the_answer_away():
    for i in range(200):
        t = build("tables", 11, i, profile="hard")
        if t.kind != "table-above":
            continue
        c = [col["name"] for col in t.source["columns"]].index(t.spec["column"])
        values = [r["values"][c] for r in t.source["rows"]]
        assert t.spec["threshold"] not in values and t.spec["threshold"] != t.answer


def test_a_printed_value_is_graded_with_its_separators():
    t = next(t for i in range(100) if (t := build("tables", 3, i)).kind == "table-sum" and t.answer >= 1000)
    assert grade(t, f"{t.answer:,}")[0] and grade(t, f"The total is {t.answer}.")[0]
    assert not grade(t, f"{t.answer + 1:,}")[0]


def test_older_generators_have_no_tables_and_other_families_are_unchanged():
    with pytest.raises(ValueError, match="no tables"):
        build("tables", 1, 0, generator=3)
    for family in ("charts", "documents", "diagrams"):
        for i in range(3):
            a, b = build(family, 2026, i, generator=3), build(family, 2026, i, generator=4)
            assert a.meta() == b.meta() and a.image == b.image
