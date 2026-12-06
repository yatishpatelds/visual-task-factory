"""Deterministic checks on every task before any model sees it.

A task is kept only if every check passes; a failure is reported with its
reason, never hidden. No model takes part.

1. rebuilds_identically: the task's seed rebuilds the same image, pixel for
   pixel, and the same question and answer.
2. answer_derived_from_data: the answer, worked out again from the stored
   data by code, equals the stored answer.
3. answer_well_formed: the answer has the declared type (a label answer is
   one of at least two options).
4. answer_not_in_question: the question does not give the answer away.
5. image_usable: the image has a sensible size and is not blank.
"""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageStat

from vtf.families import FAMILIES
from vtf.generate import build
from vtf.task import ANSWER_TYPES, Task, load_all


@dataclass
class Result:
    name: str
    passed: bool
    detail: str


def _pixels(png: bytes) -> tuple:
    """Decoded pixels: PNG bytes may differ between zlib builds, pixels may not."""
    img = Image.open(io.BytesIO(png))
    return img.size, img.mode, img.tobytes()


def check(task: Task, set_seed: int) -> list[Result]:
    out = []
    index = int(task.task_id.rsplit("-", 1)[1])
    again = build(task.family, set_seed, index)
    same = _pixels(again.image) == _pixels(task.image) and again.meta() == task.meta()
    out.append(Result("rebuilds_identically", same,
                      "The seed rebuilds the same pixels and the same task." if same else "The rebuilt task differs."))

    derived = FAMILIES[task.family].derive(task.source, task.spec)
    ok = derived == task.answer
    out.append(Result("answer_derived_from_data", ok,
                      f"Derived again from the data: {derived!r}." if ok else f"Derived {derived!r}, stored {task.answer!r}."))

    t, a = task.answer_type, task.answer
    well = (
        t in ANSWER_TYPES
        and (t != "integer" or isinstance(a, int))
        and (t != "number" or isinstance(a, (int, float)))
        and (t != "label" or (len(task.options) >= 2 and a in task.options))
        and (t != "date" or bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(a))))
        and (t != "text" or bool(str(a).strip()))
    )
    out.append(Result("answer_well_formed", well, f"A {t} answer." if well else f"{a!r} is not a valid {t} answer."))

    if t == "label":
        leak = False  # the options are listed on purpose; the answer is one of several
    else:
        leak = re.search(rf"(?<![\d.]){re.escape(str(a))}(?![\d.])", task.question) is not None
    out.append(Result("answer_not_in_question", not leak,
                      "The question does not contain the answer." if not leak else "The question contains the answer."))

    img = Image.open(io.BytesIO(task.image))
    w, h = img.size
    spread = max(ImageStat.Stat(img.convert("L")).stddev[0], 0)
    usable = 300 <= w <= 2400 and 300 <= h <= 2400 and spread > 5
    out.append(Result("image_usable", usable, f"{w}x{h} pixels, contrast {spread:.0f}."))
    return out


def validate(root: Path) -> dict:
    manifest = json.loads((root / "manifest.json").read_text())
    report = {"checked": 0, "passed": 0, "failed": []}
    for task in load_all(root):
        results = check(task, manifest["set_seed"])
        report["checked"] += 1
        if all(r.passed for r in results):
            report["passed"] += 1
        else:
            report["failed"].append({"task": task.task_id,
                                     "checks": [r.__dict__ for r in results if not r.passed]})
        (root / task.task_id / "checks.json").write_text(
            json.dumps([r.__dict__ for r in results], indent=1) + "\n")
    (root / "validation.json").write_text(json.dumps(report, indent=1) + "\n")
    return report
