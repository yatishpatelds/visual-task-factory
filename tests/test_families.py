"""Every family: tasks rebuild byte for byte, answers follow from the data, and
every generated task passes the deterministic checks."""

import json
import math
from pathlib import Path

import pytest

from vtf.families import FAMILIES
from vtf.generate import build, generate
from vtf.task import load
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


# --- generator versions -------------------------------------------------------
V1 = Path(__file__).resolve().parent.parent / "sets" / "v1"


def _horizontal_bars(generator, wanted=4):
    found = []
    for i in range(400):
        t = build("charts", SEED, i, generator)
        if t.factors.get("horizontal"):
            found.append(t)
        if len(found) == wanted:
            return found
    raise AssertionError("no horizontal bar charts found")


def test_horizontal_bars_record_the_rotation_they_draw():
    assert all(t.factors["label_rotation"] == 0 for t in _horizontal_bars(2))
    # Generator 1, which made the submitted set, recorded the rotation it did not draw.
    assert any(t.factors["label_rotation"] != 0 for t in _horizontal_bars(1, wanted=12))


def test_submitted_tasks_still_rebuild_by_their_own_rules():
    for task_id in ("charts-0000", "charts-0012", "documents-0093", "diagrams-0001"):
        task = load(V1 / task_id)
        failed = [r for r in check(task, 2026, generator=1) if not r.passed]
        assert not failed, (task_id, failed)


def test_a_few_shaded_pixels_pass_but_a_changed_drawing_fails():
    import io

    from PIL import Image

    task = build("charts", SEED, 0)
    img = Image.open(io.BytesIO(task.image))
    colour = (1, 2, 3, 255) if img.mode == "RGBA" else (1, 2, 3)

    def with_pixels_changed(n):
        changed = img.copy()
        for k in range(n):
            changed.putpixel((k % img.width, k // img.width), colour)
        buf = io.BytesIO()
        changed.save(buf, format="PNG")
        task.image = buf.getvalue()
        return next(r for r in check(task, SEED) if r.name == "rebuilds_identically")

    few = with_pixels_changed(70)
    assert few.passed and "70 edge pixels" in few.detail
    assert not with_pixels_changed(5000).passed


# ------------------------------------------------------------ difficulty profiles
def test_the_standard_profile_draws_exactly_as_generator_2():
    for family in ("charts", "documents", "diagrams"):
        for i in range(12):
            a, b = build(family, 2026, i, generator=2), build(family, 2026, i, generator=3)
            assert a.meta() | {"factors": None} == b.meta() | {"factors": None} and a.factors == b.factors
            assert a.image == b.image, (family, i)


def test_the_hard_profile_stays_in_its_ranges_and_passes_every_check():
    from vtf.profiles import RANGES

    for family in ("charts", "documents", "diagrams"):
        R = RANGES[family]["hard"]
        for i in range(10):
            t = build(family, 99, i, profile="hard")
            assert t.factors["profile"] == "hard"
            assert all(r.passed for r in check(t, 99, profile="hard")), (family, i)
            f = t.factors
            if family == "documents":
                assert R["line_items"][0] <= f["line_items"] <= R["line_items"][1]
            if t.kind.startswith("bar"):
                assert R["bar_categories"][0] <= f["categories"] <= R["bar_categories"][1]
            if t.kind.startswith(("bar-max", "bar-min")):
                assert f["top_gap_pct"] <= R["max_top_gap_pct"]
            if t.kind.startswith("graph"):
                assert R["nodes"][0] <= f["nodes"] <= R["nodes"][1]


def test_hard_shape_scenes_keep_every_shape_half_visible():
    from vtf.families.diagrams import _visible_fractions

    seen = 0
    for i in range(40):
        t = build("diagrams", 7, i, profile="hard")
        if t.factors.get("scene") == "shapes" and t.factors["overlap"]:
            seen += 1
            assert min(_visible_fractions(t.source["objects"])) >= 0.5
            assert t.factors["least_visible_pct"] >= 50
    assert seen >= 3


def test_hard_graph_lines_never_pass_under_another_node():

    from vtf.families.diagrams import H, W, _clear

    for i in range(40):
        t = build("diagrams", 11, i, profile="hard")
        if t.factors.get("scene") != "graph":
            continue
        nodes, n = t.source["nodes"], len(t.source["nodes"])
        pos = {nm: (W / 2 + 250 * math.cos(2 * math.pi * k / n), H / 2 + 250 * math.sin(2 * math.pi * k / n))
               for k, nm in enumerate(nodes)}
        for a, b in t.source["edges"]:
            assert all(_clear(pos[a], pos[b], pos[c]) for c in nodes if c not in (a, b))


def test_a_profile_needs_a_generator_that_has_it():
    with pytest.raises(ValueError):
        build("charts", 1, 0, generator=2, profile="hard")
    with pytest.raises(ValueError):
        build("charts", 1, 0, profile="extreme")


def test_a_hard_set_records_its_profile_and_validates(tmp_path):
    generate(tmp_path / "s", ["charts"], 3, 5, profile="hard")
    assert json.loads((tmp_path / "s" / "manifest.json").read_text())["profile"] == "hard"
    assert validate(tmp_path / "s")["passed"] == 3


def test_hard_invoices_never_combine_faded_ink_with_heavy_blur():
    seen = 0
    for i in range(60):
        f = build("documents", 3, i, profile="hard").factors
        if f["faded"]:
            seen += 1
            assert f["blur"] <= 1.0
    assert seen >= 10
