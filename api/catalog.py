"""What the app shows about families, question types and checks."""

from __future__ import annotations

import threading

KINDS = {
    "charts": ["bar-value", "bar-max", "bar-min", "bar-count", "bar-diff", "line-peak", "line-value",
               "pie-share", "pie-max"],
    "documents": ["invoice-total", "invoice-subtotal", "invoice-number", "invoice-date", "invoice-lines",
                  "invoice-qty", "invoice-priciest"],
    "diagrams": ["shapes-count_all", "shapes-count_kind", "shapes-leftmost", "graph-degree", "graph-linked"],
    "tables": ["table-cell", "table-max", "table-min", "table-above", "table-sum", "table-rows"],
}
FAMILY_LABEL = {"charts": "Charts", "documents": "Invoices", "diagrams": "Diagrams", "tables": "Tables"}
FAMILY_BLURB = {"charts": "Bar, line and pie charts", "documents": "Invoices, upright or tilted, clean or noisy",
                "diagrams": "Shape scenes and node-link graphs",
                "tables": "Data tables from reports and exports: find, compare, count and add"}
CHECK_LABEL = {
    "rebuilds_identically": "Rebuilds identically from its seed",
    "answer_derived_from_data": "Answer re-derived from the data",
    "answer_well_formed": "Answer has the declared type",
    "answer_not_in_question": "Question does not give the answer away",
    "image_usable": "Image has a sensible size and contrast",
}
# Not shown as difficulty dials: they name the question or chart type, and
# label_rotation was recorded but not drawn on horizontal charts in generator 1.
HIDDEN_DIALS = {"question", "chart", "scene", "label_rotation", "profile"}


def family_of(kind: str) -> str:
    return next(f for f, ks in KINDS.items() if kind in ks)


# matplotlib's pyplot keeps global state: every drawing in this process takes this lock.
DRAW_LOCK = threading.Lock()
