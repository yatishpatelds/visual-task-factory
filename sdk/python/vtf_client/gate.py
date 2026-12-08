"""Pass or fail a run, for CI: a minimum accuracy, and no real drop from a
baseline run.

Accuracy is measured on a sample of tasks, so the report gives each figure's
95% range, and compares a run with its baseline task by task when both used
the same task set (exact McNemar test): a drop that could be chance is shown
as such. By default a drop larger than max_drop fails whether or not it could
be chance; with require_significance it fails only when it is unlikely to be.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class Report:
    run: dict
    checks: list[Check] = field(default_factory=list)
    rows: list[dict] = field(default_factory=list)  # per model: accuracy, range, baseline, drop, p

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def markdown(self, server: str = "") -> str:
        r = self.run
        link = f"[run #{r['id']}]({server.rstrip('/')}/console/runs/{r['id']})" if server else f"run #{r['id']}"
        status = (f"{link} *{r.get('name', '')}*: {r['status']}, {r['done']} of {r['total']} replies, "
                  f"{r['errors']} failed requests.")
        lines = [f"### Visual Task Factory: {'✅ passed' if self.passed else '❌ failed'}", "", status, ""]
        if self.rows:
            base = any(x.get("baseline") is not None for x in self.rows)
            lines.append("| Model | Accuracy | 95% range |" + (" Baseline | Change | Task by task |" if base else ""))
            lines.append("|---|---|---|" + ("---|---|---|" if base else ""))
            for x in self.rows:
                row = f"| {x['model']} | {_pct(x['accuracy'])} ({x['correct']}/{x['total']}) | " \
                      f"{_pct(x['low'])}–{_pct(x['high'])} |"
                if base:
                    if x.get("baseline") is None:
                        row += " — | — | — |"
                    else:
                        change = x["accuracy"] - x["baseline"]
                        paired = (f"{x['worse']} worse, {x['better']} better, p={x['p']}"
                                  if x.get("p") is not None else "different task sets")
                        row += f" {_pct(x['baseline'])} | {change * 100:+.1f} pts | {paired} |"
                lines.append(row)
            lines.append("")
        lines += [f"- {'✅' if c.passed else '❌'} **{c.name}**: {c.detail}" for c in self.checks]
        return "\n".join(lines) + "\n"


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def mcnemar_p(worse: int, better: int) -> float:
    """Exact two-sided McNemar test: the chance of a split at least this uneven
    between tasks that got worse and tasks that got better if nothing changed."""
    n = worse + better
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(worse, better) + 1)) / 2 ** n
    return round(min(1.0, 2 * tail), 4)


def evaluate(run: dict, summary: dict, *, min_accuracy: float | None = None, max_errors: int | None = None,
             baseline_run: dict | None = None, baseline_summary: dict | None = None,
             paired: dict | None = None, max_drop: float | None = None,
             require_significance: bool = False, alpha: float = 0.05) -> Report:
    """paired: {model: (worse, better)} task by task against the baseline,
    when both runs used the same task set (see paired_outcomes)."""
    report = Report(run)
    ok = run["status"] == "completed"
    report.checks.append(Check("Run finished", ok, f"status {run['status']}" +
                               ("" if ok else (f": {run['error']}" if run.get("error") else ""))))
    if max_errors is not None:
        report.checks.append(Check("Failed requests", run["errors"] <= max_errors,
                                   f"{run['errors']} (at most {max_errors})"))
    overall = summary.get("overall", {})
    base_overall = (baseline_summary or {}).get("overall", {})
    base_models = list(base_overall)
    for model, cell in sorted(overall.items()):
        acc = cell["correct"] / cell["total"] if cell["total"] else 0.0
        row = {"model": model, "accuracy": acc, "correct": cell["correct"], "total": cell["total"],
               "low": cell.get("low", 0.0), "high": cell.get("high", 1.0), "baseline": None}
        # The same model in the baseline; or, one model each, those two.
        bm = model if model in base_overall else (base_models[0] if len(base_models) == 1 and len(overall) == 1
                                                  else None)
        if bm is not None and base_overall[bm]["total"]:
            row["baseline"] = base_overall[bm]["correct"] / base_overall[bm]["total"]
            row["baseline_model"] = bm
            if paired and model in paired:
                row["worse"], row["better"] = paired[model]
                row["p"] = mcnemar_p(*paired[model])
        report.rows.append(row)

        if min_accuracy is not None:
            report.checks.append(Check(f"Accuracy of {model}", acc >= min_accuracy,
                                       f"{_pct(acc)} (range {_pct(row['low'])}–{_pct(row['high'])}); "
                                       f"at least {_pct(min_accuracy)} required"))
        if max_drop is not None and baseline_run is not None:
            if row["baseline"] is None:
                report.checks.append(Check(f"Change of {model}", False,
                                           f"no matching model in baseline run #{baseline_run['id']}"))
                continue
            drop = row["baseline"] - acc
            chance = row.get("p") is not None and row["p"] >= alpha
            failed = drop > max_drop and not (require_significance and (chance or row.get("p") is None))
            if row.get("p") is None:
                why = "runs on different task sets: no task-by-task test"
            else:
                why = (f"{row['worse']} tasks worse, {row['better']} better, p={row['p']}: "
                       + ("could be chance" if chance else "unlikely to be chance"))
            report.checks.append(Check(
                f"Change of {model}", not failed,
                f"{_pct(row['baseline'])} in run #{baseline_run['id']} → {_pct(acc)} "
                f"({(acc - row['baseline']) * 100:+.1f} pts, at most {max_drop * 100:.1f} pts drop allowed); {why}"))
    if not overall and ok:
        report.checks.append(Check("Replies", False, "the run has no graded replies"))
    return report


def paired_outcomes(current: list[dict], baseline: list[dict], model_map: dict[str, str]) -> dict:
    """{model: (worse, better)}: replies matched by task and ask between two
    runs on the same task set. model_map: current model -> baseline model."""
    base = {(r["model"], r["task_id"], r.get("attempt", 0)): r["correct"] for r in baseline}
    out: dict = {}
    for r in current:
        bm = model_map.get(r["model"])
        key = (bm, r["task_id"], r.get("attempt", 0))
        if bm is None or key not in base:
            continue
        w, b = out.get(r["model"], (0, 0))
        out[r["model"]] = (w + (base[key] and not r["correct"]), b + (r["correct"] and not base[key]))
    return out
