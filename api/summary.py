"""Accuracy tables from graded replies: by model, family, question type and dial.

Every cell carries a 95% confidence interval (Wilson score) as `low` and
`high`, so small groups are read as the estimates they are: 11 of 12 correct
is 92%, but anywhere from 65% to 99% is consistent with it.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable

from api.catalog import FAMILY_LABEL, HIDDEN_DIALS, family_of
from vtf.report import _band, _order


def _add(table: dict, key, model: str, correct: bool) -> None:
    cell = table.setdefault(key, {}).setdefault(model, {"correct": 0, "total": 0})
    cell["correct"] += bool(correct)
    cell["total"] += 1


def wilson(correct: int, total: int, z: float = 1.959964) -> tuple[float, float]:
    """95% Wilson score interval for a proportion, as fractions."""
    if total == 0:
        return 0.0, 1.0
    p = correct / total
    centre = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def _with_intervals(table: dict) -> dict:
    for cells in table.values():
        for cell in cells.values():
            cell["low"], cell["high"] = wilson(cell["correct"], cell["total"])
    return table


def summarize(rows: Iterable[dict]) -> dict:
    """rows: dicts with model, family, kind, correct, error and factors."""
    overall: dict = {}
    by_family: dict = {}
    by_kind: dict = {}
    dials: dict = defaultdict(dict)
    n = errors = 0
    for r in rows:
        n += 1
        errors += bool(r.get("error"))
        _add(overall, "all", r["model"], r["correct"])
        _add(by_family, r["family"], r["model"], r["correct"])
        _add(by_kind, r["kind"], r["model"], r["correct"])
        for f, v in (r.get("factors") or {}).items():
            if f not in HIDDEN_DIALS:
                _add(dials[(r["family"], f)], _band(f, v), r["model"], r["correct"])
    for table in (overall, by_family, by_kind, *dials.values()):
        _with_intervals(table)
    models = sorted({m for cells in by_family.values() for m in cells})
    return {
        "replies": n, "errors": errors, "models": models, "overall": overall.get("all", {}),
        "by_family": [{"family": f, "label": FAMILY_LABEL.get(f, f), "results": by_family[f]} for f in sorted(by_family)],
        "by_kind": [{"kind": k, "family": family_of(k), "results": by_kind[k]} for k in sorted(by_kind)],
        "dials": [{"family": fam, "factor": fac, "label": fac.replace("_", " "),
                   "bands": [{"band": b, "results": bands[b]} for b in sorted(bands, key=_order)]}
                  for (fam, fac), bands in sorted(dials.items()) if len(bands) >= 2],
    }


def consistency(rows: Iterable[dict]) -> dict:
    """For runs that ask each task several times: per model, how many tasks
    were right every time, at least once, by majority, and how often every
    ask gave the same answer. rows: model, family, task_index, correct, parsed, error."""
    asks: dict = defaultdict(list)
    for r in rows:
        asks[(r["model"], r["family"], r["task_index"])].append(r)
    out: dict = {}
    for (model, _f, _i), group in asks.items():
        m = out.setdefault(model, {"tasks": 0, "all_correct": 0, "any_correct": 0, "majority_correct": 0, "same_answer": 0})
        right = sum(bool(g["correct"]) for g in group)
        answers = {repr(g["parsed"]) for g in group}
        m["tasks"] += 1
        m["all_correct"] += right == len(group)
        m["any_correct"] += right > 0
        m["majority_correct"] += right * 2 > len(group)
        m["same_answer"] += len(answers) == 1 and not any(g["error"] for g in group)
    return out


def mcnemar_p(worse: int, better: int) -> float:
    """Exact two-sided McNemar test on paired outcomes: the chance of a split
    at least this uneven between tasks that got worse and tasks that got better
    if the level made no difference. Small (under 0.05): the change is real."""
    n = worse + better
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(worse, better) + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 4)


def sweep_summary(rows: Iterable[dict], sweep_id: str) -> dict:
    """Accuracy at each level of a sweep set's dial, per model. rows: model,
    task_index, attempt, correct. For a paired sweep (same content at every
    level) each level is also compared with the first, task by task."""
    from vtf.sweeps import get, split

    sweep = get(sweep_id)
    by_level: dict = {}
    outcome: dict = {}  # (model, base, attempt) -> {level: correct}
    for r in rows:
        level, base = split(r["task_index"])
        _add(by_level, level, r["model"], r["correct"])
        outcome.setdefault((r["model"], base, r.get("attempt", 0)), {})[level] = bool(r["correct"])
    _with_intervals(by_level)
    levels = []
    for level, value in enumerate(sweep.values):
        entry: dict = {"level": level, "value": value, "results": by_level.get(level, {})}
        if sweep.paired and level > 0:
            vs: dict = {}
            for (model, _b, _a), o in outcome.items():
                if 0 in o and level in o:
                    c = vs.setdefault(model, {"pairs": 0, "worse": 0, "better": 0})
                    c["pairs"] += 1
                    c["worse"] += o[0] and not o[level]
                    c["better"] += o[level] and not o[0]
            for c in vs.values():
                c["p"] = mcnemar_p(c["worse"], c["better"])
            entry["vs_first"] = vs
        levels.append(entry)
    return {"id": sweep_id, "family": sweep.family, "dial": sweep.dial, "label": sweep.label, "unit": sweep.unit,
            "paired": sweep.paired, "levels": levels}
