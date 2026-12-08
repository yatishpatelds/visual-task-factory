"""Charts: bar, line and pie charts drawn from data the generator chose.

Difficulty is set on purpose and recorded in `factors`, so the findings can say
how accuracy changes as each one grows: how many categories, rotated labels,
a log scale, value labels shown or not, how close the top two values are, how
many series share a plot.
"""

from __future__ import annotations

import io
import random

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from vtf.profiles import ranges
from vtf.sweeps import Pins
from vtf.task import GENERATOR_VERSION, Task

FAMILY = "charts"
WORDS = ["North", "South", "East", "West", "Central", "Coastal", "Alpine", "Delta", "Harbor",
         "Prairie", "Summit", "Valley", "Mesa", "Lakes", "Forest", "Canyon", "Island", "Plains"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
# The hard profile draws from longer lists (new names appended, so the standard
# profile's draws are unchanged).
WORDS_HARD = WORDS + ["Ridge", "Meadow", "Bay", "Highland", "Glacier", "Orchard"]
SERIES = ["Alpha", "Bravo", "Cedar", "Dune"]
SERIES_HARD = SERIES + ["Ember", "Fjord"]
TOPICS = ["Sales by region", "Visitors by site", "Orders by store", "Incidents by area", "Output by plant"]


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, metadata={"Software": None})
    plt.close(fig)
    return buf.getvalue()


# --- deriving answers from the data alone (also used by validate.py) ---------
def derive(source: dict, spec: dict):
    q = spec["q"]
    if source["chart"] in ("bar", "pie"):
        values = dict(zip(source["labels"], source["values"]))
        if q == "value":
            return values[spec["label"]]
        if q == "share":
            return round(100 * values[spec["label"]] / sum(source["values"]), 1)
        if q == "max":
            return max(values, key=values.get)
        if q == "min":
            return min(values, key=values.get)
        if q == "count":
            return len(values)
        if q == "diff":
            return values[spec["a"]] - values[spec["b"]]
    if source["chart"] == "line":
        ys = source["series"][spec["series"]]
        if q == "peak":
            return source["x"][ys.index(max(ys))]
        if q == "value":
            return ys[source["x"].index(spec["x"])]
    raise ValueError(f"cannot derive {spec} for {source['chart']}")


def _gap_pct(values: list[float], top: bool) -> float:
    s = sorted(values, reverse=top)
    span = (max(values) - min(values)) or 1
    return round(100 * abs(s[0] - s[1]) / span, 1)


def make(seed: int, generator: int = GENERATOR_VERSION, profile: str = "standard",
         pins: dict | None = None) -> Task:
    rng = random.Random(seed)
    R = ranges(FAMILY, profile)
    pin = Pins(pins)
    chart = pin("chart", rng.choice(R["chart"]))
    if chart == "bar":
        task = _bar(rng, seed, generator, R, profile, pin)
    elif chart == "line":
        task = _line(rng, seed, R, profile)
    else:
        task = _pie(rng, seed, R, profile)
    if profile != "standard":
        task.factors["profile"] = profile
    return task


def _bar(rng: random.Random, seed: int, generator: int, R: dict, profile: str, pin: Pins) -> Task:
    words = WORDS if profile == "standard" else WORDS_HARD
    while True:
        n = pin("categories", rng.randint(*R["bar_categories"]))
        labels = rng.sample(words, n)
        log = rng.random() < R["log_scale_p"]
        values = [rng.randint(5, 2000) if log else rng.randint(2, 100) for _ in labels]
        q = rng.choice(["value", "max", "min", "count", "diff"])
        if q in ("max", "min") and not R["min_top_gap_pct"] <= _gap_pct(values, q == "max") <= R["max_top_gap_pct"]:
            continue  # a tie by eye is not a fair question; the hard profile keeps the top two close
        if len(set(values)) == len(values):
            break
    rotate = pin("label_rotation", rng.choice(R["rotation"]))
    show_values = pin("value_labels", rng.random() < R["value_labels_p"])
    horizontal = pin("horizontal", rng.random() < R["horizontal_p"])
    if horizontal and generator >= 2:
        rotate = 0  # category labels sit level on the y axis: record what is drawn
    grid = rng.random() < R["gridlines_p"]
    title = rng.choice(TOPICS)

    fig, ax = plt.subplots(figsize=(8, 5))
    if horizontal:
        bars = ax.barh(labels, values, color="#4C72B0")
    else:
        bars = ax.bar(labels, values, color="#4C72B0")
        plt.setp(ax.get_xticklabels(), rotation=rotate, ha="right" if rotate else "center")
    if log:
        (ax.set_xscale if horizontal else ax.set_yscale)("log")
    if show_values:
        ax.bar_label(bars, fmt="%d", fontsize=8)
    if grid:
        ax.grid(axis="x" if horizontal else "y", alpha=0.4)
    ax.set_title(title)
    fig.tight_layout()

    spec: dict = {"q": q}
    tolerance = 0.0
    if q == "value":
        spec["label"] = rng.choice(labels)
        question = f"In the chart \"{title}\", what is the value for {spec['label']}?"
        answer_type = "number"
        value = values[labels.index(spec["label"])]
        # Read by eye: 3% of the axis on a linear scale, 8% of the value on a log one.
        tolerance = round(max(1.0, 0.08 * value) if log else max(1.0, 0.03 * max(values)), 2)
    elif q == "diff":
        a, b = rng.sample(labels, 2)
        spec.update(a=a, b=b)
        question = f"In the chart \"{title}\", what is the value for {a} minus the value for {b}?"
        answer_type = "number"
        tolerance = round(max(2.0, 0.06 * max(values)), 2)
    elif q == "count":
        question = f"How many bars are in the chart \"{title}\"?"
        answer_type = "integer"
    else:
        word = "highest" if q == "max" else "lowest"
        question = f"In the chart \"{title}\", which category has the {word} value?"
        answer_type = "label"
    source = {"chart": "bar", "labels": labels, "values": values, "title": title}
    factors = {"chart": "bar", "question": q, "categories": n, "label_rotation": rotate,
               "log_scale": log, "value_labels": show_values, "horizontal": horizontal,
               "gridlines": grid}
    if q in ("max", "min"):
        factors["top_gap_pct"] = _gap_pct(values, q == "max")
    return Task(
        task_id="", family=FAMILY, kind=f"bar-{q}", question=question,
        answer=derive(source, spec), answer_type=answer_type, seed=seed, factors=factors,
        source=source, spec=spec, options=labels if answer_type == "label" else [],
        tolerance=tolerance, image=_png(fig),
    )


def _line(rng: random.Random, seed: int, R: dict, profile: str) -> Task:
    names = SERIES if profile == "standard" else SERIES_HARD
    k = rng.randint(*R["line_series"])
    months = MONTHS[: rng.randint(*R["line_points"])]
    while True:
        series = {names[i]: [rng.randint(10, 90) for _ in months] for i in range(k)}
        ys = series[names[rng.randrange(k)]]
        low, high = sorted(ys)[-2:]
        if high - low >= 3:
            break
    name = next(s for s, v in series.items() if v is ys)
    q = rng.choice(["peak", "value"])
    markers = rng.random() < R["markers_p"]
    grid = rng.random() < R["gridlines_p"]
    fig, ax = plt.subplots(figsize=(8, 5))
    for s, v in series.items():
        ax.plot(months, v, marker="o" if markers else None, label=s)
    if k > 1:
        ax.legend(loc="upper left", fontsize=8)
    if grid:
        ax.grid(alpha=0.4)
    ax.set_title("Monthly index")
    ax.set_ylim(0, 100)
    fig.tight_layout()
    spec: dict = {"q": q, "series": name}
    tolerance = 0.0
    which = f" for series {name}" if k > 1 else ""
    if q == "peak":
        question = f"In which month is the line{which} at its highest?"
        answer_type, options = "label", months
    else:
        spec["x"] = rng.choice(months)
        question = f"What is the value of the line{which} in {spec['x']}?"
        answer_type, options, tolerance = "number", [], 4.0
    source = {"chart": "line", "x": months, "series": series}
    factors = {"chart": "line", "question": q, "series": k, "points": len(months),
               "markers": markers, "gridlines": grid}
    return Task(
        task_id="", family=FAMILY, kind=f"line-{q}", question=question,
        answer=derive(source, spec), answer_type=answer_type, seed=seed, factors=factors,
        source=source, spec=spec, options=options, tolerance=tolerance, image=_png(fig),
    )


def _pie(rng: random.Random, seed: int, R: dict, profile: str) -> Task:
    words = WORDS if profile == "standard" else WORDS_HARD
    while True:
        n = rng.randint(*R["pie_slices"])
        labels = rng.sample(words, n)
        values = [rng.randint(3, 60) for _ in labels]
        if R["pie_min_top_gap_pct"] <= _gap_pct(values, True) <= R["pie_max_top_gap_pct"] and len(set(values)) == n:
            break
    q = rng.choice(["max", "share"])
    pct = rng.random() < R["percent_labels_p"]
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.pie(values, labels=labels, autopct="%1.0f%%" if pct else None, startangle=rng.choice([0, 90, 140]),
           textprops={"fontsize": 9})
    ax.set_title("Share of total")
    fig.tight_layout()
    spec: dict = {"q": q}
    if q == "max":
        question = "Which category has the largest share of the pie?"
        answer_type, options, tolerance = "label", labels, 0.0
    else:
        spec["label"] = rng.choice(labels)
        question = f"What percentage of the total is {spec['label']}?"
        answer_type, options, tolerance = "number", [], 3.0
    source = {"chart": "pie", "labels": labels, "values": values}
    factors = {"chart": "pie", "question": q, "categories": n, "percent_labels": pct}
    if q == "max":
        factors["top_gap_pct"] = _gap_pct(values, True)
    return Task(
        task_id="", family=FAMILY, kind=f"pie-{q}", question=question,
        answer=derive(source, spec), answer_type=answer_type, seed=seed, factors=factors,
        source=source, spec=spec, options=options, tolerance=tolerance, image=_png(fig),
    )
