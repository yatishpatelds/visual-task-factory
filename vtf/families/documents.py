"""Documents: invoices drawn from data the generator chose.

The printed values (invoice number, date, line items, totals) come from the
data, so the answer is known before the image exists. Difficulty is set on
purpose: more line items, a smaller font, a tilted scan, blur, speckle noise,
faded ink, and the way the date is written.
"""

from __future__ import annotations

import io
import random
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from vtf.profiles import ranges
from vtf.sweeps import Pins
from vtf.task import GENERATOR_VERSION, Task

FAMILY = "documents"
VENDORS = ["Northwind Supplies", "Bluefield Paper Co.", "Granite Tools Ltd", "Harbor Office Goods",
           "Kestrel Electrical", "Lumen Print House", "Orchard Packaging", "Summit Lab Supply"]
ITEMS = ["Copy paper (box)", "Stapler, heavy duty", "Toner cartridge", "Ballpoint pens (box)",
         "Desk lamp", "USB-C cable", "Whiteboard markers", "Filing cabinet key", "Label printer roll",
         "Safety gloves (pair)", "Extension lead", "Packing tape", "Notebook, ruled", "Monitor stand",
         "Cleaning wipes", "Envelopes (pack)", "Calculator", "Shelf bracket", "Cable ties (bag)", "Mouse pad"]
# The hard profile lists up to 20 rows: more names to draw from (appended, so the
# standard profile's draws are unchanged).
ITEMS_HARD = ITEMS + ["Printer paper (ream)", "Desk organiser", "Wireless keyboard", "Binder clips (box)",
                      "Sticky notes (pack)", "HDMI adapter", "First aid kit", "Bin liners (roll)"]
DATE_FORMATS = {"iso": "%Y-%m-%d", "long": "%-d %B %Y", "us_text": "%b %-d, %Y"}


def _font(size: int) -> ImageFont.FreeTypeFont:
    # Pillow's own bundled font: the same on every machine, so images rebuild byte for byte.
    return ImageFont.load_default(size=size)


def derive(source: dict, spec: dict):
    q = spec["q"]
    items = source["items"]
    subtotal = round(sum(i["qty"] * i["price"] for i in items), 2)
    tax = round(subtotal * source["tax_rate"] / 100, 2)
    if q == "total":
        return round(subtotal + tax, 2)
    if q == "subtotal":
        return subtotal
    if q == "number":
        return source["number"]
    if q == "date":
        return source["date"]
    if q == "lines":
        return len(items)
    if q == "qty":
        return next(i["qty"] for i in items if i["desc"] == spec["item"])
    if q == "priciest":
        return max(items, key=lambda i: i["qty"] * i["price"])["desc"]
    raise ValueError(f"cannot derive {spec}")


def make(seed: int, generator: int = GENERATOR_VERSION, profile: str = "standard",
         pins: dict | None = None) -> Task:
    rng = random.Random(seed)
    R = ranges(FAMILY, profile)
    pin = Pins(pins)
    names = ITEMS if profile == "standard" else ITEMS_HARD
    while True:
        n = pin("line_items", rng.randint(*R["line_items"]))
        items = [{"desc": d, "qty": rng.randint(1, 24), "price": round(rng.uniform(0.5, 180), 2)}
                 for d in rng.sample(names, n)]
        totals = sorted((i["qty"] * i["price"] for i in items), reverse=True)
        if n == 1 or totals[0] - totals[1] >= 1.0:
            break
    vendor = rng.choice(VENDORS)
    number = f"INV-{rng.randint(10000, 99999)}"
    day = date(2025, 1, 1) + timedelta(days=rng.randrange(365))
    tax_rate = rng.choice([0, 5, 8, 10, 20])
    date_format = rng.choice(list(DATE_FORMATS))
    source = {"vendor": vendor, "number": number, "date": day.isoformat(), "tax_rate": tax_rate,
              "items": items}

    font_size = pin("font_size", rng.choice(R["font_size"]))
    rotation = pin("rotation_deg", rng.choice(R["rotation_deg"]))
    blur = rng.choice(R["blur"])
    noise = pin("noise", rng.choice(R["noise"]))
    faded = pin("faded", rng.random() < R["faded_p"])
    if faded and R["max_blur_if_faded"] is not None and blur > R["max_blur_if_faded"]:
        blur = rng.choice([b for b in R["blur"] if b <= R["max_blur_if_faded"]])
    blur = pin("blur", blur)
    # The speckles are random too. In a sweep they come from their own stream,
    # so the question drawn next is the same at every noise level.
    paint = random.Random(seed ^ 0x5EED) if pin else rng
    image = _draw(source, date_format, font_size, rotation, blur, noise, faded, paint)

    q = rng.choice(["total", "subtotal", "number", "date", "lines", "qty", "priciest"])
    spec: dict = {"q": q}
    options: list[str] = []
    tolerance = 0.0
    if q == "total":
        question, answer_type, tolerance = "What is the total amount due on this invoice?", "number", 0.005
    elif q == "subtotal":
        question, answer_type, tolerance = "What is the subtotal on this invoice, before tax?", "number", 0.005
    elif q == "number":
        question, answer_type = "What is the invoice number?", "text"
    elif q == "date":
        question, answer_type = "What is the invoice date?", "date"
    elif q == "lines":
        question, answer_type = "How many line items does this invoice list?", "integer"
    elif q == "qty":
        spec["item"] = rng.choice(items)["desc"]
        question, answer_type = f"What quantity of \"{spec['item']}\" is invoiced?", "integer"
    else:
        question, answer_type = "Which line item has the highest line total?", "label"
        options = [i["desc"] for i in items]
    factors = {"question": q, "line_items": n, "font_size": font_size, "rotation_deg": rotation,
               "blur": blur, "noise": noise, "faded": faded, "date_format": date_format}
    if profile != "standard":
        factors["profile"] = profile
    return Task(
        task_id="", family=FAMILY, kind=f"invoice-{q}", question=question,
        answer=derive(source, spec), answer_type=answer_type, seed=seed, factors=factors,
        source=source, spec=spec, options=options, tolerance=tolerance, image=image,
    )


def _draw(source, date_format, size, rotation, blur, noise, faded, rng) -> bytes:
    ink = (120, 120, 120) if faded else (20, 20, 20)
    f, fb, fs = _font(size), _font(int(size * 1.6)), _font(max(10, size - 3))
    line = int(size * 1.6)
    width = 900
    height = 330 + line * (len(source["items"]) + 6)
    img = Image.new("RGB", (width, height), "white")
    d = ImageDraw.Draw(img)
    d.text((40, 30), source["vendor"], font=fb, fill=ink)
    d.text((40, 30 + int(size * 2.2)), "12 Market Street, Springfield", font=fs, fill=ink)
    d.text((600, 30), "INVOICE", font=fb, fill=ink)
    shown = date.fromisoformat(source["date"]).strftime(DATE_FORMATS[date_format])
    d.text((600, 30 + int(size * 2.2)), f"No. {source['number']}", font=f, fill=ink)
    d.text((600, 30 + int(size * 3.6)), f"Date: {shown}", font=f, fill=ink)
    y = 200
    cols = (40, 520, 620, 760)
    for x, head in zip(cols, ("Description", "Qty", "Unit price", "Amount")):
        d.text((x, y), head, font=f, fill=ink)
    y += line
    d.line((40, y - 6, width - 40, y - 6), fill=ink, width=1)
    subtotal = 0.0
    for item in source["items"]:
        amount = item["qty"] * item["price"]
        subtotal += amount
        for x, text in zip(cols, (item["desc"], str(item["qty"]), f"{item['price']:.2f}", f"{amount:,.2f}")):
            d.text((x, y), text, font=f, fill=ink)
        y += line
    subtotal = round(subtotal, 2)
    tax = round(subtotal * source["tax_rate"] / 100, 2)
    d.line((520, y + 4, width - 40, y + 4), fill=ink, width=1)
    y += line // 2
    for label, value in (("Subtotal", subtotal), (f"Tax ({source['tax_rate']}%)", tax),
                         ("Total due", round(subtotal + tax, 2))):
        d.text((520, y), label, font=f, fill=ink)
        d.text((760, y), f"{value:,.2f}", font=f, fill=ink)
        y += line
    d.text((40, height - 50), "Payment within 30 days. Thank you for your business.", font=fs, fill=ink)

    if rotation:
        img = img.rotate(rotation, resample=Image.BICUBIC, expand=True, fillcolor="white")
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    if noise:
        px = img.load()
        w, h = img.size
        for _ in range(int(w * h * noise)):
            x, yy = rng.randrange(w), rng.randrange(h)
            v = rng.choice((0, 255))
            px[x, yy] = (v, v, v)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()
