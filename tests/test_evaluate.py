"""Resuming a run: replies are kept, failed requests are asked again."""

import json

from vtf.evaluate import already_done


def row(task_id, model, error=None):
    return {"task_id": task_id, "model": model, "reply": "" if error else "7", "error": error, "correct": not error}


def test_no_results_yet(tmp_path):
    assert already_done(tmp_path / "results.jsonl") == set()


def test_failed_requests_are_asked_again(tmp_path):
    results = tmp_path / "results.jsonl"
    rows = [row("charts-0000", "a"), row("charts-0001", "a", error="APITimeoutError: timed out"), row("charts-0001", "b")]
    results.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert already_done(results) == {("charts-0000", "a"), ("charts-0001", "b")}
    # The failed row is gone, so the new reply will be that pair's only row.
    assert [json.loads(line) for line in results.read_text().splitlines()] == [rows[0], rows[2]]


def test_a_file_without_errors_is_left_untouched(tmp_path):
    results = tmp_path / "results.jsonl"
    text = json.dumps(row("charts-0000", "a")) + "\n"
    results.write_text(text)
    already_done(results)
    assert results.read_text() == text
