"""Generate a task set: N tasks per family, each from its own seed.

A task's seed is derived from the set's seed, the family and the task's index,
so the same command always writes the same set (byte for byte on the same
machine; on another platform the same tasks, with at most a few anti-aliased
edge pixels shaded differently), and any single task can be rebuilt on its own.
The manifest records the generator version and the difficulty profile, so a
set keeps rebuilding by the rules it was made with.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from vtf.families import FAMILIES
from vtf.profiles import PROFILES
from vtf.task import GENERATOR_VERSION, PROFILES_SINCE, Task


def task_seed(set_seed: int, family: str, index: int) -> int:
    digest = hashlib.sha256(f"{set_seed}:{family}:{index}".encode()).hexdigest()
    return int(digest[:12], 16)


def build(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION,
          profile: str = "standard") -> Task:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}")
    if profile != "standard" and generator < PROFILES_SINCE:
        raise ValueError(f"generator {generator} has only the standard profile")
    task = FAMILIES[family].make(task_seed(set_seed, family, index), generator=generator, profile=profile)
    task.task_id = f"{family}-{index:04d}"
    return task


def generate(out: Path, families: list[str], per_family: int, set_seed: int,
             generator: int = GENERATOR_VERSION, profile: str = "standard") -> list[Task]:
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty: choose a new folder, so no set is overwritten")
    out.mkdir(parents=True, exist_ok=True)
    tasks = []
    for family in families:
        for i in range(per_family):
            task = build(family, set_seed, i, generator, profile)
            task.write(out)
            tasks.append(task)
    manifest = {"set_seed": set_seed, "generator": generator, "profile": profile, "families": families,
                "per_family": per_family,
                "tasks": [t.task_id for t in tasks]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    return tasks
