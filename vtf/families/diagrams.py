"""Diagrams: shape scenes and node-link graphs drawn from data the generator chose.

Shapes: count shapes of one colour and kind, count all shapes, or say which
colour the leftmost shape is. Graphs: the degree of a node, or whether two
nodes are directly linked. Difficulty is set on purpose: more objects,
overlapping shapes, colours close to each other, more edges.
"""

from __future__ import annotations

import io
import math
import random

from PIL import Image, ImageDraw, ImageFont

from vtf.profiles import ranges
from vtf.sweeps import Pins
from vtf.task import GENERATOR_VERSION, Task

FAMILY = "diagrams"
COLOURS = {"red": (220, 50, 47), "blue": (38, 110, 210), "green": (60, 160, 70),
           "orange": (245, 140, 20), "purple": (130, 70, 180)}
# Close to the colours above: used only when the "similar colours" dial is on.
LOOKALIKES = {"teal": (40, 150, 140), "pink": (230, 110, 160), "navy": (28, 52, 130), "lime": (150, 200, 60)}
SHAPES = ["circle", "square", "triangle"]
W, H = 900, 640


def derive(source: dict, spec: dict):
    q = spec["q"]
    if source["scene"] == "shapes":
        objs = source["objects"]
        if q == "count_kind":
            return sum(1 for o in objs if o["colour"] == spec["colour"] and o["shape"] == spec["shape"])
        if q == "count_all":
            return len(objs)
        if q == "leftmost":
            return min(objs, key=lambda o: o["x"] - o["r"])["colour"]
    if source["scene"] == "graph":
        edges = [tuple(e) for e in source["edges"]]
        if q == "degree":
            return sum(1 for e in edges if spec["node"] in e)
        if q == "linked":
            a, b = spec["a"], spec["b"]
            return "yes" if (a, b) in edges or (b, a) in edges else "no"
    raise ValueError(f"cannot derive {spec}")


def _clear(a, b, c, margin=34.0) -> bool:
    """Whether segment a-b stays at least `margin` pixels away from point c."""
    (ax, ay), (bx, by), (cx, cy) = a, b, c
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / ((dx * dx + dy * dy) or 1)))
    return math.dist((ax + t * dx, ay + t * dy), (cx, cy)) >= margin


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=False)
    return buf.getvalue()


def make(seed: int, generator: int = GENERATOR_VERSION, profile: str = "standard",
         pins: dict | None = None) -> Task:
    rng = random.Random(seed)
    R = ranges(FAMILY, profile)
    pin = Pins(pins)
    scene = pin("scene", "shapes" if rng.random() < R["shapes_p"] else "graph")
    task = _shapes(rng, seed, R, pin) if scene == "shapes" else _graph(rng, seed, R, pin)
    if profile != "standard":
        task.factors["profile"] = profile
    return task


def _draw_shape(d: ImageDraw.ImageDraw, o: dict, fill, outline) -> None:
    x, y, r = o["x"], o["y"], o["r"]
    if o["shape"] == "circle":
        d.ellipse((x - r, y - r, x + r, y + r), fill=fill, outline=outline)
    elif o["shape"] == "square":
        d.rectangle((x - r, y - r, x + r, y + r), fill=fill, outline=outline)
    else:
        d.polygon([(x, y - r), (x - r, y + r), (x + r, y + r)], fill=fill, outline=outline)


def _visible_fractions(objs: list[dict]) -> list[float]:
    """How much of each shape is left uncovered by the shapes drawn after it."""
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    for i, o in enumerate(objs, start=1):
        _draw_shape(d, o, i, i)
    shown = mask.histogram()
    out = []
    for i, o in enumerate(objs, start=1):
        alone = Image.new("L", (W, H), 0)
        _draw_shape(ImageDraw.Draw(alone), o, 1, 1)
        out.append(shown[i] / (alone.histogram()[1] or 1))
    return out


def _shapes(rng: random.Random, seed: int, R: dict, pin: Pins) -> Task:
    n = pin("objects", rng.randint(*R["objects"]))
    overlap = rng.random() < R["overlap_p"]
    similar = rng.random() < R["similar_p"]
    palette = dict(COLOURS, **({k: LOOKALIKES[k] for k in R["lookalikes"]} if similar else {}))
    objs: list[dict] = []
    tries = 0
    while len(objs) < n and tries < 5000:
        tries += 1
        r = rng.randint(*R["radius"])
        o = {"shape": rng.choice(SHAPES), "colour": rng.choice(list(palette)),
             "x": rng.randint(r + 10, W - r - 10), "y": rng.randint(r + 10, H - r - 10), "r": r}
        # Without the overlap dial, centres stay 2.15 times the larger radius
        # apart: circles never touch, but two squares on a diagonal can overlap
        # at a corner. With the dial, shapes may overlap, with centres at least
        # 0.9 times the larger radius apart.
        min_gap = 0.9 if overlap else 2.15
        if all(math.dist((o["x"], o["y"]), (p["x"], p["y"])) > min_gap * max(o["r"], p["r"]) for p in objs):
            # The hard profile also keeps every shape at least min_visible uncovered,
            # so crowding makes a scene harder to count, not impossible.
            if R["min_visible"] and overlap and min(_visible_fractions([*objs, o])) < R["min_visible"]:
                continue
            objs.append(o)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    for o in objs:
        _draw_shape(d, o, palette[o["colour"]], "black")
    source = {"scene": "shapes", "objects": objs}
    lefts = sorted(o["x"] - o["r"] for o in objs)
    q = rng.choice(["count_kind", "count_all", "leftmost"])
    if q == "leftmost" and (len(lefts) < 2 or lefts[1] - lefts[0] < 15):
        q = "count_all"  # two shapes almost level: not a fair "leftmost" question
    spec: dict = {"q": q}
    options: list[str] = []
    if q == "count_kind":
        pick = rng.choice(objs)
        spec.update(colour=pick["colour"], shape=pick["shape"])
        question, answer_type = f"How many {pick['colour']} {pick['shape']}s are in the picture?", "integer"
    elif q == "count_all":
        question, answer_type = "How many shapes are in the picture in total?", "integer"
    else:
        question, answer_type = "What colour is the shape furthest to the left?", "label"
        options = sorted(palette)
    factors = {"scene": "shapes", "question": q, "objects": len(objs), "overlap": overlap,
               "similar_colours": similar}
    if R["min_visible"] and overlap:
        factors["least_visible_pct"] = round(100 * min(_visible_fractions(objs)), 1)
    return Task(
        task_id="", family=FAMILY, kind=f"shapes-{q}", question=question,
        answer=derive(source, spec), answer_type=answer_type, seed=seed, factors=factors,
        source=source, spec=spec, options=options, image=_png(img),
    )


def _graph(rng: random.Random, seed: int, R: dict, pin: Pins) -> Task:
    n = pin("nodes", rng.randint(*R["nodes"]))
    names = [chr(ord("A") + i) for i in range(n)]
    density = rng.choice(R["density"])
    pairs = [(a, b) for i, a in enumerate(names) for b in names[i + 1:]]
    edges = [p for p in pairs if rng.random() < density] or [pairs[0]]
    layout = rng.choice(R["layout"])
    pos: dict = {}
    if layout == "random":
        # A line passing through a third node would read as two links: re-place
        # the nodes until no line comes near a node it does not join.
        for _ in range(200):
            pos = {}
            for nm in names:
                while True:
                    p = (rng.randint(60, W - 60), rng.randint(60, H - 60))
                    if all(math.dist(p, q) > 110 for q in pos.values()):
                        pos[nm] = p
                        break
            if all(_clear(pos[a], pos[b], pos[c]) for a, b in edges for c in names if c not in (a, b)):
                break
        else:
            layout = "circle"
    if layout == "circle":
        # On a circle, a chord never passes through another node.
        pos = {nm: (W / 2 + 250 * math.cos(2 * math.pi * i / n), H / 2 + 250 * math.sin(2 * math.pi * i / n))
               for i, nm in enumerate(names)}
        if R["clear_chords"]:
            # With many nodes on the circle, a short chord passes under its
            # neighbour's disc and would read as two links: leave such chords out.
            edges = [(a, b) for a, b in edges if all(_clear(pos[a], pos[b], pos[c]) for c in names if c not in (a, b))]
            edges = edges or [(names[0], names[n // 2])]
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    for a, b in edges:
        d.line((*pos[a], *pos[b]), fill=(90, 90, 90), width=2)
    font = ImageFont.load_default(size=22)
    for nm, (x, y) in pos.items():
        d.ellipse((x - 22, y - 22, x + 22, y + 22), fill=(235, 240, 250), outline=(30, 60, 120), width=2)
        d.text((x, y), nm, font=font, fill="black", anchor="mm")
    source = {"scene": "graph", "nodes": names, "edges": [list(e) for e in edges], "layout": layout}
    q = rng.choice(["degree", "linked"])
    spec: dict = {"q": q}
    options: list[str] = []
    if q == "degree":
        spec["node"] = rng.choice(names)
        question, answer_type = f"How many lines connect directly to node {spec['node']}?", "integer"
    else:
        a, b = rng.sample(names, 2)
        spec.update(a=a, b=b)
        question, answer_type, options = f"Is node {a} directly connected to node {b} by a line?", "label", ["yes", "no"]
    factors = {"scene": "graph", "question": q, "nodes": n, "edges": len(edges), "layout": layout}
    return Task(
        task_id="", family=FAMILY, kind=f"graph-{q}", question=question,
        answer=derive(source, spec), answer_type=answer_type, seed=seed, factors=factors,
        source=source, spec=spec, options=options, image=_png(img),
    )
