"""A visual task: one image, one question, and an answer known by construction.

The generator draws the image from data it chose itself, so the correct
answer is never a model's opinion. The data (`source`) and the question
(`spec`) are kept with the task, so the answer can be derived again by code
(see `validate.py`) and the image rebuilt byte for byte from the seed.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

FORMAT_VERSION = 1

# The drawing rules a set was made with, recorded in its manifest. A change that
# alters any image or task bumps it; older sets keep rebuilding by their own rules.
#   1: the submitted set (sets/v1, whose manifest predates this field)
#   2: horizontal bar charts record label_rotation 0, since their labels are drawn level
#   3: adds difficulty profiles (vtf/profiles.py); the standard profile draws exactly as 2
#   4: adds the tables family; the other families draw exactly as 3
GENERATOR_VERSION = 4
PROFILES_SINCE = 3  # the first generator version with a profile other than "standard"
SWEEPS_SINCE = 3  # sweeps (vtf/sweeps.py) pin dials; unpinned draws are unchanged, so no new version

# How an answer is graded. Every type is graded by code, never by a model.
ANSWER_TYPES = {
    "integer": "a whole number",
    "number": "a number",
    "label": "one of the options given",
    "text": "the exact text as printed",
    "date": "a date written as YYYY-MM-DD",
}


@dataclass
class Task:
    task_id: str
    family: str
    kind: str
    question: str
    answer: str | int | float
    answer_type: str
    seed: int
    factors: dict
    source: dict
    spec: dict
    options: list[str] = field(default_factory=list)
    tolerance: float = 0.0
    image: bytes = field(default=b"", repr=False)

    def prompt(self) -> str:
        """The text sent with the image: the question and the answer format."""
        lines = [self.question]
        if self.options:
            lines.append("Options: " + ", ".join(self.options))
        lines.append(f"Answer with only {ANSWER_TYPES[self.answer_type]}, and nothing else.")
        return "\n".join(lines)

    def meta(self) -> dict:
        data = asdict(self)
        data.pop("image")
        data["format_version"] = FORMAT_VERSION
        data["prompt"] = self.prompt()
        return data

    def write(self, root: Path) -> Path:
        folder = root / self.task_id
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "image.png").write_bytes(self.image)
        (folder / "task.json").write_text(json.dumps(self.meta(), indent=1, sort_keys=True) + "\n")
        return folder


def load(folder: Path) -> Task:
    data = json.loads((folder / "task.json").read_text())
    data.pop("format_version", None)
    data.pop("prompt", None)
    return Task(**data, image=(folder / "image.png").read_bytes())


def load_all(root: Path) -> list[Task]:
    return [load(p.parent) for p in sorted(root.glob("*/task.json"))]
