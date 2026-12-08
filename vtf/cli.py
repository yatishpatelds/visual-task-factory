"""vtf: generate, validate, evaluate and report on visual tasks."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from vtf.families import FAMILIES


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="vtf", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="write a task set")
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--per-family", type=int, default=40)
    # The submitted sets were made from these three; tables (generator 4) is opt-in here.
    g.add_argument("--families", default="charts,documents,diagrams",
                   help=f"comma-separated, from: {', '.join(FAMILIES)}")
    g.add_argument("--seed", type=int, default=2026)
    g.add_argument("--profile", default="standard", choices=["standard", "hard"],
                   help="difficulty profile (see vtf/profiles.py)")

    v = sub.add_parser("validate", help="run the deterministic checks on a task set")
    v.add_argument("tasks", type=Path)

    e = sub.add_parser("evaluate", help="ask the models every task and grade the replies")
    e.add_argument("tasks", type=Path)
    e.add_argument("--out", type=Path, required=True)
    e.add_argument("--env", type=Path, default=Path(".env"))
    e.add_argument("--workers", type=int, default=6)
    e.add_argument("--limit", type=int, default=None)

    rg = sub.add_parser("regrade", help="grade the stored replies again with the current grading code")
    rg.add_argument("tasks", type=Path)
    rg.add_argument("--results", type=Path, required=True)

    r = sub.add_parser("report", help="write the findings tables and charts")
    r.add_argument("tasks", type=Path)
    r.add_argument("--results", type=Path, required=True)
    r.add_argument("--out", type=Path, required=True)

    a = p.parse_args(argv)
    if a.command == "generate":
        from vtf.generate import generate

        families = [f.strip() for f in a.families.split(",") if f.strip()]
        unknown = set(families) - set(FAMILIES)
        if unknown:
            p.error(f"unknown families: {', '.join(sorted(unknown))}")
        tasks = generate(a.out, families, a.per_family, a.seed, profile=a.profile)
        print(f"{len(tasks)} tasks in {a.out}")
    elif a.command == "validate":
        from vtf.validate import validate

        rep = validate(a.tasks)
        print(f"{rep['passed']} of {rep['checked']} tasks pass every check")
        for f in rep["failed"]:
            print(f"  {f['task']}: " + "; ".join(c["name"] + ": " + c["detail"] for c in f["checks"]))
        return 0 if not rep["failed"] else 1
    elif a.command == "evaluate":
        from vtf.evaluate import evaluate

        print(f"results in {evaluate(a.tasks, a.out, a.env, a.workers, a.limit)}")
    elif a.command == "regrade":
        from vtf.evaluate import regrade

        n, changed = regrade(a.tasks, a.results)
        print(f"{n} replies graded again, {changed} verdicts changed")
    elif a.command == "report":
        from vtf.report import build

        print(json.dumps(build(a.tasks, a.results, a.out)["overall"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
