"""Accuracy tables from graded replies: by model, family, question type and dial."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable

from api.catalog import FAMILY_LABEL, HIDDEN_DIALS, family_of
from vtf.report import _band, _order


def _add(table: dict, key, model: str, correct: bool) -> None:
    cell = table.setdefault(key, {}).setdefault(model, {"correct": 0, "total": 0})
    cell["correct"] += bool(correct)
    cell["total"] += 1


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
    models = sorted({m for cells in by_family.values() for m in cells})
    return {
        "replies": n, "errors": errors, "models": models, "overall": overall.get("all", {}),
        "by_family": [{"family": f, "label": FAMILY_LABEL.get(f, f), "results": by_family[f]} for f in sorted(by_family)],
        "by_kind": [{"kind": k, "family": family_of(k), "results": by_kind[k]} for k in sorted(by_kind)],
        "dials": [{"family": fam, "factor": fac, "label": fac.replace("_", " "),
                   "bands": [{"band": b, "results": bands[b]} for b in sorted(bands, key=_order)]}
                  for (fam, fac), bands in sorted(dials.items()) if len(bands) >= 2],
    }
