"""The report: counts, tables and charts come from the graded replies alone."""

import json

from vtf.generate import generate
from vtf.report import _band, build


def test_bands_group_numeric_dials():
    assert _band("categories", 5) == "3-6"
    assert _band("categories", 12) == "11-14"
    assert _band("font_size", 14) == "14"
    assert _band("log_scale", True) == "True"  # not a number band


def test_report_counts_every_reply(tmp_path):
    sets = tmp_path / "set"
    tasks = generate(sets, ["charts", "diagrams"], 4, 11)
    rows = []
    for i, t in enumerate(tasks):
        for model, correct in (("strong", True), ("weak", i % 2 == 0)):
            rows.append({"task_id": t.task_id, "family": t.family, "kind": t.kind, "model": model,
                         "answer": t.answer, "parsed": None, "correct": correct,
                         "error": None if correct or model == "strong" else ("APIError: down" if i == 1 else None),
                         "reply": "x"})
    results = tmp_path / "results.jsonl"
    results.write_text("".join(json.dumps(r) + "\n" for r in rows))

    summary = build(sets, results, tmp_path / "report")

    assert summary["tasks"] == 8 and summary["replies"] == 16 and summary["errors"] == 1
    assert summary["overall"] == {"strong": [8, 8], "weak": [4, 8]}
    assert summary["by_family"]["strong / charts"] == [4, 4]
    text = (tmp_path / "report" / "findings-data.md").read_text()
    assert "8 tasks, 2 models, 16 graded replies (1 request errors, counted as wrong)." in text
    assert "| strong | 100% (8/8) |" in text
    assert "## Examples of wrong answers" in text
    assert json.loads((tmp_path / "report" / "summary.json").read_text()) == summary
    assert list((tmp_path / "report").glob("*.png"))  # one chart per dial with two or more settings
