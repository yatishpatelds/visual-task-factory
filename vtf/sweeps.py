"""Controlled difficulty sweeps: one dial stepped through fixed levels.

A sweep set draws each base task once per level, from the same seed, with the
dial pinned to that level and everything else drawn as usual. Where the dial
only changes how the image is drawn (blur, tilt, label angle...), the tasks at
every level are the same invoice or chart with the same question and answer,
so accuracy can be compared level by level on identical content. Where the
dial changes the data itself (number of bars, line items, objects), the tasks
share a seed but not their content.

A task in a sweep set has the index `level * STRIDE + base`, so a task is
still named by (family, index) and rebuilds from (set seed, index, sweep).

Sets without a sweep draw exactly as before: pins are applied only when given.
"""

from __future__ import annotations

from dataclasses import dataclass, field

STRIDE = 100_000  # more than any base index a set can scan


@dataclass(frozen=True)
class Sweep:
    family: str
    dial: str  # the factor it varies, as recorded in task.factors
    label: str
    values: tuple
    fixed: dict = field(default_factory=dict)  # dials held constant at every level
    paired: bool = True  # same content at every level (False: the dial changes the data)
    unit: str = ""

    def pins(self, level: int) -> dict:
        return {**self.fixed, self.dial: self.values[level]}


SWEEPS: dict[str, Sweep] = {
    "bar-label-angle": Sweep("charts", "label_rotation", "Bar chart label angle", (0, 45, 90),
                             {"chart": "bar", "horizontal": False}, unit="°"),
    "bar-value-labels": Sweep("charts", "value_labels", "Bar chart value labels", (False, True),
                              {"chart": "bar"}),
    "bar-categories": Sweep("charts", "categories", "Number of bars", (4, 8, 12, 16),
                            {"chart": "bar"}, paired=False),
    "invoice-blur": Sweep("documents", "blur", "Invoice blur", (0, 0.6, 1.2, 1.5),
                          {"faded": False}),
    "invoice-noise": Sweep("documents", "noise", "Invoice speckle noise", (0, 0.02, 0.05, 0.07)),
    "invoice-tilt": Sweep("documents", "rotation_deg", "Invoice tilt", (0, 3, 5, 8), unit="°"),
    "invoice-font": Sweep("documents", "font_size", "Invoice font size", (12, 14, 16, 18, 22), unit="px"),
    "invoice-lines": Sweep("documents", "line_items", "Invoice line items", (2, 6, 10, 14, 18), paired=False),
    "shape-count": Sweep("diagrams", "objects", "Shapes in a scene", (5, 10, 20, 30, 40),
                         {"scene": "shapes"}, paired=False),
    "table-borders": Sweep("tables", "borders", "Table rules", ("full", "rows", "none")),
    "table-font": Sweep("tables", "font_size", "Table font size", (12, 14, 16, 18), unit="px"),
    "table-rows": Sweep("tables", "rows", "Rows in a table", (4, 8, 12, 16, 20), paired=False),
    "graph-nodes": Sweep("diagrams", "nodes", "Nodes in a graph", (4, 6, 8, 10, 12),
                         {"scene": "graph"}, paired=False),
}


def get(sweep_id: str) -> Sweep:
    if sweep_id not in SWEEPS:
        raise ValueError(f"unknown sweep {sweep_id!r}: choose from {', '.join(SWEEPS)}")
    return SWEEPS[sweep_id]


def split(index: int) -> tuple[int, int]:
    """(level, base index) of a task in a sweep set."""
    return divmod(index, STRIDE)


def pins_for(sweep_id: str | None, index: int) -> tuple[dict | None, int]:
    """The pins and the base index for a task: (None, index) without a sweep."""
    if not sweep_id:
        return None, index
    sweep = get(sweep_id)
    level, base = split(index)
    if not 0 <= level < len(sweep.values):
        raise ValueError(f"index {index} has no level in sweep {sweep_id!r}")
    return sweep.pins(level), base


class Pins:
    """Pins a drawn value: `pin("blur", rng.choice(...))`. The draw always
    happens, so the random stream, and every later draw, is the same whether or
    not a dial is pinned; only values that depend on the pinned one change."""

    def __init__(self, pins: dict | None):
        self.pins = pins or {}

    def __bool__(self) -> bool:
        return bool(self.pins)

    def __call__(self, name: str, drawn):
        return self.pins.get(name, drawn)
