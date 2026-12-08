"""Turn graded results into findings: where each model is strong and weak.

Everything here is counted from results.jsonl and the tasks' recorded
factors; no model is asked anything. Numeric factors are split into bands
(for example 3-6, 7-10, 11-14 categories) so a trend can be read.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from vtf.task import load_all

BANDS = {
    "categories": [(3, 6), (7, 10), (11, 14)],
    "line_items": [(2, 4), (5, 8), (9, 12)],
    "objects": [(4, 10), (11, 20), (21, 30)],
    "nodes": [(4, 6), (7, 9), (10, 12)],
    "edges": [(1, 8), (9, 20), (21, 66)],
    "series": [(1, 1), (2, 2), (3, 4)],
    "points": [(6, 8), (9, 12)],
    "top_gap_pct": [(0, 5), (5, 15), (15, 100)],
    "font_size": [(14, 14), (16, 18), (22, 22)],
    "rows": [(4, 7), (8, 12), (13, 20)],
}


def _band(name: str, value):
    if name in BANDS and isinstance(value, (int, float)) and not isinstance(value, bool):
        for lo, hi in BANDS[name]:
            if lo <= value <= hi:
                return f"{lo}-{hi}" if lo != hi else str(lo)
    return str(value)


def _order(v: str):
    """Settings in numeric order where they are numbers or bands ("1.5" before "5")."""
    try:
        return (0, float(v.split("-")[0]), v)
    except ValueError:
        return (1, 0.0, v)


def _pct(c: int, n: int) -> str:
    return f"{100 * c / n:.0f}% ({c}/{n})" if n else "-"


def build(tasks_dir: Path, results_path: Path, out: Path) -> dict:
    tasks = {t.task_id: t for t in load_all(tasks_dir)}
    rows = [json.loads(line) for line in results_path.read_text().splitlines()]
    models = sorted({r["model"] for r in rows})
    out.mkdir(parents=True, exist_ok=True)

    def tally(key):
        acc = defaultdict(lambda: [0, 0])
        for r in rows:
            for k in key(r):
                acc[k][0] += r["correct"]
                acc[k][1] += 1
        return acc

    overall = tally(lambda r: [(r["model"],)])
    by_family = tally(lambda r: [(r["model"], r["family"])])
    by_kind = tally(lambda r: [(r["model"], r["kind"])])
    by_factor = tally(lambda r: [
        (r["model"], r["family"], f, _band(f, v))
        for f, v in tasks[r["task_id"]].factors.items() if f not in ("question", "chart", "scene")])
    errors = sum(1 for r in rows if r["error"])

    lines = ["# Findings", "",
             (f"{len(tasks)} tasks, {len(models)} models, {len(rows)} graded replies"
              f" ({errors} request errors, counted as wrong)."), "",
             "Every answer was graded by code against the value the image was drawn from.", "",
             "## Accuracy by model and family", "",
             "| Model | All | " + " | ".join(sorted({t.family for t in tasks.values()})) + " |",
             "|---|---|" + "---|" * len({t.family for t in tasks.values()})]
    families = sorted({t.family for t in tasks.values()})
    for m in models:
        cells = [_pct(*overall[(m,)])] + [_pct(*by_family[(m, f)]) for f in families]
        lines.append(f"| {m} | " + " | ".join(cells) + " |")

    lines += ["", "## Accuracy by question type", "", "| Question type | " + " | ".join(models) + " |",
              "|---|" + "---|" * len(models)]
    for kind in sorted({r["kind"] for r in rows}):
        lines.append(f"| {kind} | " + " | ".join(_pct(*by_kind[(m, kind)]) for m in models) + " |")

    lines += ["", "## How difficulty changes accuracy", "",
              "Each row is one setting of one difficulty dial; the counts show how many tasks had it.", ""]
    keys = sorted({k[1:3] for k in by_factor})
    for family, factor in keys:
        values = sorted({k[3] for k in by_factor if k[1:3] == (family, factor)}, key=_order)
        if len(values) < 2:
            continue
        lines += [f"### {family}: {factor.replace('_', ' ')}", "",
                  "| Setting | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
        for v in values:
            lines.append(f"| {v} | " + " | ".join(_pct(*by_factor[(m, family, factor, v)]) for m in models) + " |")
        lines.append("")
        _chart(out / f"{family}-{factor}.png", f"{family}: {factor.replace('_', ' ')}", values, models,
               [[_rate(by_factor[(m, family, factor, v)]) for v in values] for m in models])

    wrong = [r for r in rows if not r["correct"]]
    lines += ["## Examples of wrong answers", "", "| Task | Model | Question | Expected | Reply |", "|---|---|---|---|---|"]
    seen = set()
    for r in wrong:
        if (r["kind"], r["model"]) in seen:
            continue
        seen.add((r["kind"], r["model"]))
        reply = (r["error"] or r["reply"]).replace("\n", " ").replace("|", "/")[:80]
        q = tasks[r["task_id"]].question.replace("|", "/")
        lines.append(f"| {r['task_id']} | {r['model']} | {q} | {r['answer']} | {reply} |")
    (out / "findings-data.md").write_text("\n".join(lines) + "\n")
    summary = {"tasks": len(tasks), "replies": len(rows), "errors": errors,
               "overall": {m: overall[(m,)] for m in models},
               "by_family": {f"{m} / {f}": by_family[(m, f)] for m in models for f in families}}
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    return summary


def _rate(c_n) -> float:
    c, n = c_n
    return 100 * c / n if n else float("nan")


def _chart(path: Path, title: str, values, models, series):
    fig, ax = plt.subplots(figsize=(6, 3.4))
    width = 0.8 / max(1, len(models))
    for i, (m, ys) in enumerate(zip(models, series)):
        ax.bar([x + i * width for x in range(len(values))], ys, width, label=m)
    ax.set_xticks([x + width * (len(models) - 1) / 2 for x in range(len(values))], values)
    ax.set_ylim(0, 100)
    ax.set_ylabel("accuracy %")
    ax.set_title(title, fontsize=10)
    ax.legend(fontsize=7)
    fig.tight_layout()
    fig.savefig(path, dpi=100, metadata={"Software": None})
    plt.close(fig)
