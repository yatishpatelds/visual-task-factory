"""Tables: data tables as they appear in reports, statements and exports.

The generator chooses the rows and values first, then draws them, so every
answer is known before the image exists. Questions ask for what a reader of a
table has to do: find a cell by its row and column, find the row with the
highest or lowest value, count the rows above a threshold, add up a column,
and count the rows.

Difficulty is set on purpose and recorded in `factors`: the number of rows and
columns, the rules drawn between cells (a full grid, lines between rows only,
or none), banded rows, the font size, and thousands separators.
"""

from __future__ import annotations

import io
import random

from PIL import Image, ImageDraw, ImageFont

from vtf.profiles import ranges
from vtf.sweeps import Pins
from vtf.task import GENERATOR_VERSION, Task

FAMILY = "tables"

# Each theme: the title, what a row is, its row names, and numeric columns as
# (header, low, high, decimals). Headers carry no digits, so no question
# contains a number a model could copy as its answer.
THEMES = [
    ("Regional sales", "region",
     ["North East", "North West", "Midlands", "South Coast", "Capital", "Highlands", "Lakeside", "Riverside",
      "Harbour", "Valley", "Plains", "Uplands", "Coastal", "Central", "Borders", "Islands", "Forest", "Heath",
      "Marsh", "Downs"],
     [("Units sold", 120, 9800, 0), ("Revenue ($)", 2000, 98000, 0), ("Returns", 0, 420, 0),
      ("Growth (%)", -18, 42, 1), ("New customers", 5, 900, 0), ("Avg order ($)", 12, 480, 2)]),
    ("Warehouse stock", "product",
     ["Copper wire", "Steel bolts", "Pine planks", "Glass panels", "Rubber seals", "Paint, white",
      "Cement bags", "Roof tiles", "Hinges", "Door handles", "Light switches", "Pipe fittings", "Sandpaper",
      "Wood glue", "Brackets", "Floor tiles", "Insulation", "Cable trunking", "Wall plugs", "Drill bits"],
     [("In stock", 0, 5000, 0), ("Reorder level", 20, 900, 0), ("Unit cost ($)", 1, 260, 2),
      ("Lead time (days)", 1, 45, 0), ("On order", 0, 2400, 0), ("Weight (kg)", 1, 95, 1)]),
    ("Clinic activity", "clinic",
     ["Oak Street", "Elm Park", "Mill Lane", "Station Road", "Hilltop", "Bridgeway", "Market Square",
      "Church Lane", "Kingsway", "Parkside", "Westgate", "Eastfield", "Southbank", "Northcote", "Greenway",
      "Fairview", "Brookside", "Meadow", "Castle Hill", "Seaview"],
     [("Patients", 150, 8800, 0), ("Staff", 4, 96, 0), ("Avg wait (min)", 3, 75, 1),
      ("Satisfaction (%)", 52, 99, 0), ("Referrals", 0, 640, 0), ("Missed visits", 0, 380, 0)]),
    ("Support teams", "team",
     ["Atlas", "Beacon", "Comet", "Delta", "Ember", "Falcon", "Granite", "Harbor", "Indigo", "Juniper",
      "Kestrel", "Lumen", "Meridian", "Nova", "Onyx", "Pioneer", "Quartz", "Raven", "Summit", "Tundra"],
     [("Tickets closed", 40, 4200, 0), ("Open tickets", 0, 600, 0), ("Avg response (h)", 1, 48, 1),
      ("Members", 3, 40, 0), ("Escalations", 0, 220, 0), ("Csat score", 60, 100, 0)]),
]
QUESTIONS = ["cell", "max", "min", "above", "sum", "rows"]


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)  # bundled with Pillow: the same everywhere


def _fmt(value: float, decimals: int, thousands: bool) -> str:
    return f"{value:,.{decimals}f}" if thousands else f"{value:.{decimals}f}"


def derive(source: dict, spec: dict):
    rows, cols = source["rows"], source["columns"]
    q = spec["q"]
    if q == "rows":
        return len(rows)
    c = [col["name"] for col in cols].index(spec["column"])
    values = [r["values"][c] for r in rows]
    if q == "cell":
        return next(r["values"][c] for r in rows if r["label"] == spec["row"])
    if q in ("max", "min"):
        pick = max(values) if q == "max" else min(values)
        return rows[values.index(pick)]["label"]
    if q == "above":
        return sum(v > spec["threshold"] for v in values)
    if q == "sum":
        return round(sum(values), 2)
    raise ValueError(f"cannot derive {spec}")


def _gap_pct(values: list[float], top: bool) -> float:
    s = sorted(values, reverse=top)
    span = (max(values) - min(values)) or 1
    return round(100 * abs(s[0] - s[1]) / span, 1)


def make(seed: int, generator: int = GENERATOR_VERSION, profile: str = "standard",
         pins: dict | None = None) -> Task:
    rng = random.Random(seed)
    R = ranges(FAMILY, profile)
    pin = Pins(pins)
    title, row_kind, names, columns = rng.choice(THEMES)
    n = pin("rows", rng.randint(*R["rows"]))
    k = pin("columns", rng.randint(*R["columns"]))
    labels = rng.sample(names, n)
    chosen = rng.sample(columns, k)
    cols = [{"name": h, "decimals": d} for h, _lo, _hi, d in chosen]
    data = []
    for h, lo, hi, d in chosen:
        while True:  # distinct values in a column, so "which row" questions have one answer
            col = [round(rng.uniform(lo, hi), d) if d else rng.randint(lo, hi) for _ in range(n)]
            if len(set(col)) == n:
                break
        data.append(col)
    rows = [{"label": labels[i], "values": [data[c][i] for c in range(k)]} for i in range(n)]
    source = {"title": title, "row_kind": row_kind, "rows": rows, "columns": cols}

    borders = pin("borders", rng.choice(R["borders"]))
    banded = pin("banded", rng.random() < R["banded_p"])
    font_size = pin("font_size", rng.choice(R["font_size"]))
    thousands = pin("thousands", rng.random() < R["thousands_p"])

    # The question. A "which row" question needs a clear winner; a count needs a
    # threshold that no value sits on; a sum is asked of whole-number columns only.
    q = rng.choice(QUESTIONS)
    spec: dict = {"q": q}
    options: list[str] = []
    answer_type, tolerance = "number", 0.0
    if q != "rows":
        usable = [i for i, c in enumerate(cols) if q not in ("sum", "above") or c["decimals"] == 0]
        if q in ("max", "min"):
            usable = [i for i in usable if _gap_pct(data[i], q == "max") >= R["min_gap_pct"]]
        if not usable:
            q, spec = "rows", {"q": "rows"}
        else:
            ci = rng.choice(usable)
            spec["column"] = cols[ci]["name"]
    col_name = spec.get("column", "")
    if q == "cell":
        spec["row"] = rng.choice(labels)
        question = f"In the table, what is the \"{col_name}\" value for {spec['row']}?"
        if cols[[c["name"] for c in cols].index(col_name)]["decimals"] == 0:
            answer_type = "integer"
    elif q in ("max", "min"):
        word = "highest" if q == "max" else "lowest"
        question = f"In the table, which {row_kind} has the {word} \"{col_name}\"?"
        answer_type, options = "label", list(labels)
    elif q == "above":
        # A whole-number threshold strictly between two neighbouring values, so
        # no value sits on it, and never equal to the count it asks for.
        values = sorted(data[[c["name"] for c in cols].index(col_name)])
        gaps = [i for i in range(1, n) if values[i] - values[i - 1] >= 2]
        rng.shuffle(gaps)
        fits = [i for i in gaps if values[i - 1] + 1 != n - i]  # threshold above values[i-1], below values[i]
        if fits:
            threshold = values[fits[0] - 1] + 1
            spec["threshold"] = threshold
            question = f"In the table, how many rows have \"{col_name}\" above {_fmt(threshold, 0, thousands)}?"
            answer_type = "integer"
        else:
            q, spec = "rows", {"q": "rows"}
            question = f"How many {row_kind} rows does the table list, not counting the header?"
            answer_type = "integer"
    elif q == "sum":
        question = f"In the table, what is the total of the \"{col_name}\" column, over all rows?"
        answer_type = "integer"
    else:
        question = f"How many {row_kind} rows does the table list, not counting the header?"
        answer_type = "integer"

    answer = derive(source, spec)
    if answer_type == "integer":
        answer = int(answer)
    image = _draw(source, borders, banded, font_size, thousands)
    factors = {"question": q, "rows": n, "columns": k, "borders": borders, "banded": banded,
               "font_size": font_size, "thousands": thousands}
    if q in ("max", "min"):
        factors["top_gap_pct"] = _gap_pct(data[[c["name"] for c in cols].index(col_name)], q == "max")
    if profile != "standard":
        factors["profile"] = profile
    return Task(
        task_id="", family=FAMILY, kind=f"table-{q}", question=question, answer=answer,
        answer_type=answer_type, seed=seed, factors=factors, source=source, spec=spec, options=options,
        tolerance=tolerance, image=image,
    )


def _draw(source: dict, borders: str, banded: bool, size: int, thousands: bool) -> bytes:
    f = _font(size)
    ft = _font(int(size * 1.4))
    rows, cols = source["rows"], source["columns"]
    head = [source["row_kind"].capitalize(), *[c["name"] for c in cols]]
    cells = [[r["label"], *[_fmt(v, c["decimals"], thousands) for v, c in zip(r["values"], cols)]] for r in rows]
    pad, line = int(size * 0.8), int(size * 2.0)
    measure = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    widths = [int(max(measure.textlength(str(row[i]), font=f) for row in [head, *cells])) + 2 * pad
              for i in range(len(head))]
    left, top = 40, 40 + int(size * 2.6)
    width = max(left * 2 + sum(widths), 480)
    height = max(top + line * (len(rows) + 1) + 50, 320)
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    ink, rule, shade, band = (25, 25, 25), (150, 150, 150), (228, 232, 238), (244, 246, 249)
    d.text((left, 34), source["title"], font=ft, fill=ink)
    xs = [left]
    for w in widths:
        xs.append(xs[-1] + w)
    right = xs[-1]
    d.rectangle((left, top, right, top + line), fill=shade)
    for i, row in enumerate(cells):
        y0 = top + line * (i + 1)
        if banded and i % 2 == 1:
            d.rectangle((left, y0, right, y0 + line), fill=band)
    for r, row in enumerate([head, *cells]):
        y = top + line * r + (line - size) // 2
        for i, text in enumerate(row):
            text = str(text)
            if i == 0:  # labels left-aligned, numbers right-aligned, as in printed tables
                d.text((xs[i] + pad, y), text, font=f, fill=ink)
            else:
                d.text((xs[i + 1] - pad - measure.textlength(text, font=f), y), text, font=f, fill=ink)
    bottom = top + line * (len(rows) + 1)
    if borders in ("full", "rows"):
        for r in range(len(rows) + 2):
            y = top + line * r
            d.line((left, y, right, y), fill=rule, width=1)
    else:  # "none": a single rule under the header
        d.line((left, top + line, right, top + line), fill=rule, width=1)
    if borders == "full":
        for x in xs:
            d.line((x, top, x, bottom), fill=rule, width=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()
