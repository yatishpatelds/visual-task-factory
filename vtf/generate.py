"""Generate a task set: N tasks per family, each from its own seed.

A task's seed is derived from the set's seed, the family and the task's index,
so the same command always writes the same set (pixel for pixel on any
machine, byte for byte on the same one), and any single
task can be rebuilt on its own.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from vtf.families import FAMILIES
from vtf.task import Task


def task_seed(set_seed: int, family: str, index: int) -> int:
    digest = hashlib.sha256(f"{set_seed}:{family}:{index}".encode()).hexdigest()
    return int(digest[:12], 16)


def build(family: str, set_seed: int, index: int) -> Task:
    task = FAMILIES[family].make(task_seed(set_seed, family, index))
    task.task_id = f"{family}-{index:04d}"
    return task


def generate(out: Path, families: list[str], per_family: int, set_seed: int) -> list[Task]:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty: choose a new folder, so no set is overwritten")
    out.mkdir(parents=True, exist_ok=True)
    tasks = []
    for family in families:
        for i in range(per_family):
            task = build(family, set_seed, i)
            task.write(out)
            tasks.append(task)
    manifest = {"set_seed": set_seed, "families": families, "per_family": per_family,
                "tasks": [t.task_id for t in tasks]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return tasks
