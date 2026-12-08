"""Difficulty profiles: the ranges each generator draws its dials from.

"standard" is the submitted set's rules (sets/v1): its images are unchanged.
"hard" pushes every dial on which v1 showed the models start to fail
(FINDINGS.md: counting, tilted and noisy invoices, close colours, crowded
graphs, long bar charts, log scales), so the set can also rank models that
are near the ceiling on v1.

Each choice list is drawn from uniformly, so a value listed twice is twice as
likely. A (low, high) pair is an inclusive integer range.
"""

from __future__ import annotations

PROFILES = ("standard", "hard")

RANGES: dict[str, dict[str, dict]] = {
    "charts": {
        "standard": {
            "chart": ["bar", "bar", "line", "pie"],
            "bar_categories": (3, 14), "log_scale_p": 0.2, "value_labels_p": 0.35, "gridlines_p": 0.5,
            "rotation": [0, 0, 45, 90], "horizontal_p": 0.25, "min_top_gap_pct": 1.0, "max_top_gap_pct": 100.0,
            "line_series": (1, 4), "line_points": (6, 12), "markers_p": 0.5,
            "pie_slices": (3, 9), "pie_min_top_gap_pct": 4.0, "pie_max_top_gap_pct": 100.0, "percent_labels_p": 0.5,
        },
        "hard": {
            "chart": ["bar", "bar", "line", "pie"],
            "bar_categories": (10, 20), "log_scale_p": 0.4, "value_labels_p": 0.1, "gridlines_p": 0.25,
            "rotation": [0, 45, 90, 90], "horizontal_p": 0.25, "min_top_gap_pct": 1.0, "max_top_gap_pct": 6.0,
            "line_series": (3, 6), "line_points": (10, 12), "markers_p": 0.25,
            "pie_slices": (7, 12), "pie_min_top_gap_pct": 3.0, "pie_max_top_gap_pct": 10.0, "percent_labels_p": 0.25,
        },
    },
    "documents": {
        "standard": {
            "line_items": (2, 12), "font_size": [14, 16, 18, 22], "rotation_deg": [0, 0, 0, 1.5, 3, 5],
            "blur": [0, 0, 0.6, 1.2], "noise": [0, 0, 0.02, 0.05], "faded_p": 0.25, "max_blur_if_faded": None,
        },
        "hard": {
            "line_items": (12, 20), "font_size": [12, 14, 16], "rotation_deg": [0, 3, 5, 8],
            "blur": [0, 0.8, 1.2, 1.5], "noise": [0, 0.03, 0.05, 0.07], "faded_p": 0.4,
            # Faded ink under heavy blur left digits unreadable to a person in the first
            # v2 draw, so a faded invoice draws its blur from the lighter values only.
            "max_blur_if_faded": 1.0,
        },
    },
    "diagrams": {
        "standard": {
            "shapes_p": 0.6, "objects": (4, 30), "radius": (18, 42), "overlap_p": 0.35, "similar_p": 0.3,
            "lookalikes": ["teal", "pink"], "min_visible": None,
            "nodes": (4, 12), "density": [0.2, 0.35, 0.5], "layout": ["circle", "random"], "clear_chords": False,
        },
        "hard": {
            "shapes_p": 0.6, "objects": (25, 50), "radius": (12, 28), "overlap_p": 0.5, "similar_p": 0.7,
            "lookalikes": ["teal", "pink", "navy", "lime"], "min_visible": 0.5,
            "nodes": (9, 16), "density": [0.35, 0.5, 0.6], "clear_chords": True,
            # Scattered layouts cannot place 9+ nodes with every line clear of other nodes.
            "layout": ["circle"],
        },
    },
    "tables": {
        "standard": {
            "rows": (4, 10), "columns": (2, 4), "borders": ["full", "full", "rows", "none"], "banded_p": 0.4,
            "font_size": [14, 16, 18], "thousands_p": 0.5, "min_gap_pct": 3.0,
        },
        "hard": {
            "rows": (12, 20), "columns": (4, 6), "borders": ["rows", "none", "none"], "banded_p": 0.2,
            "font_size": [12, 13, 14], "thousands_p": 0.3, "min_gap_pct": 1.0,
        },
    },
}


def ranges(family: str, profile: str) -> dict:
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}: choose from {', '.join(PROFILES)}")
    return RANGES[family][profile]
