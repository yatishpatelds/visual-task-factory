"""HTTP API for the Visual Task Factory web app.

Run locally:  uvicorn api.main:app --reload
Settings (environment or the .env file named by ENV_FILE, default .env):
  model settings      as in .env.example; without them, asking a model is off
  APP_PASSWORD        if set, POST /api/ask needs it in the X-Demo-Password header
  MAX_MODEL_CALLS     model requests allowed per client IP per hour (default 30)

Tasks are rebuilt on the server from (family, set seed, index), so the answer
used for grading never comes from the client. Generating, checking and
grading are all done by code; only /api/ask calls a model.
"""

from __future__ import annotations

import hmac
import json
import os
import random
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from vtf.evaluate import _ask, models_from_env, read_env
from vtf.generate import build
from vtf.grading import grade
from vtf.report import _band, _order
from vtf.task import Task, load_all
from vtf.validate import check

ROOT = Path(__file__).resolve().parent.parent
SETS = ROOT / "sets" / "v1"
RESULTS = ROOT / "results" / "v1"
REPO_URL = "https://github.com/yatishpatelds/visual-task-factory"

KINDS = {
    "charts": ["bar-value", "bar-max", "bar-min", "bar-count", "bar-diff", "line-peak", "line-value",
               "pie-share", "pie-max"],
    "documents": ["invoice-total", "invoice-subtotal", "invoice-number", "invoice-date", "invoice-lines",
                  "invoice-qty", "invoice-priciest"],
    "diagrams": ["shapes-count_all", "shapes-count_kind", "shapes-leftmost", "graph-degree", "graph-linked"],
}
FAMILY_LABEL = {"charts": "Charts", "documents": "Invoices", "diagrams": "Diagrams"}
FAMILY_BLURB = {"charts": "Bar, line and pie charts", "documents": "Invoices, upright or tilted, clean or noisy",
                "diagrams": "Shape scenes and node-link graphs"}
CHECK_LABEL = {
    "rebuilds_identically": "Rebuilds identically from its seed",
    "answer_derived_from_data": "Answer re-derived from the data",
    "answer_well_formed": "Answer has the declared type",
    "answer_not_in_question": "Question does not give the answer away",
    "image_usable": "Image has a sensible size and contrast",
}
# Recorded on every bar chart but drawn only on vertical ones (see FINDINGS.md), so not shown as a dial.
HIDDEN_DIALS = {"question", "chart", "scene", "label_rotation"}

app = FastAPI(title="Visual Task Factory API", version="1.0.0", docs_url="/api/docs", openapi_url="/api/openapi.json")

# matplotlib's pyplot keeps global state: draw one image at a time.
_draw = threading.Lock()


# ----------------------------------------------------------------- settings
@lru_cache
def settings() -> dict[str, str]:
    return read_env(Path(os.environ.get("ENV_FILE", ROOT / ".env")))


@lru_cache
def configured_models():
    """[(model, client)] for every configured role, and why none are, if so."""
    try:
        ms = models_from_env(settings())
    except SystemExit as exc:
        return [], str(exc)
    from openai import OpenAI

    return [(m, OpenAI(base_url=m.endpoint, api_key=m.key, timeout=120, max_retries=0)) for m in ms], ""


def max_calls() -> int:
    try:
        return max(0, int(settings().get("MAX_MODEL_CALLS", "30")))
    except ValueError:
        return 30


class Limiter:
    """At most `limit` model requests per client in any rolling hour."""

    def __init__(self, window: float = 3600.0):
        self.window, self.hits, self.lock = window, defaultdict(deque), threading.Lock()

    def take(self, key: str, n: int, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) + n > limit:
                return False, max(0, limit - len(q))
            q.extend([now] * n)
            return True, limit - len(q)


limiter = Limiter()


# -------------------------------------------------------------------- tasks
@lru_cache(maxsize=512)
def task_at(family: str, set_seed: int, index: int) -> Task:
    with _draw:
        return build(family, set_seed, index)


@lru_cache(maxsize=512)
def checks_for(family: str, set_seed: int, index: int) -> tuple:
    task = task_at(family, set_seed, index)
    with _draw:
        return tuple(check(task, set_seed))


def _valid(family: str, set_seed: int, index: int) -> None:
    if family not in KINDS:
        raise HTTPException(404, f"unknown family {family!r}")
    if not (0 <= set_seed < 2**31 and 0 <= index < 10**9):
        raise HTTPException(422, "set seed or index out of range")


def task_payload(family: str, set_seed: int, index: int) -> dict:
    t = task_at(family, set_seed, index)
    return {
        "id": t.task_id, "family": family, "family_label": FAMILY_LABEL[family], "kind": t.kind,
        "set_seed": set_seed, "index": index, "seed": t.seed,
        "question": t.question, "options": t.options, "prompt": t.prompt(),
        "answer": t.answer, "answer_type": t.answer_type, "tolerance": t.tolerance,
        "factors": {k: v for k, v in t.factors.items() if k not in HIDDEN_DIALS},
        "image_url": f"/api/tasks/{family}/{set_seed}/{index}/image.png",
        "checks": [{"name": r.name, "label": CHECK_LABEL.get(r.name, r.name), "passed": r.passed, "detail": r.detail}
                   for r in checks_for(family, set_seed, index)],
    }


class GenerateRequest(BaseModel):
    family: str
    kind: str = "any"
    set_seed: int = Field(2026, ge=0, lt=2**31)


class AskRequest(BaseModel):
    family: str
    set_seed: int = Field(ge=0, lt=2**31)
    index: int = Field(ge=0, lt=10**9)
    models: list[str] = Field(min_length=1, max_length=8)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/meta")
def meta():
    ms, why = configured_models()
    return {
        "families": [{"id": f, "label": FAMILY_LABEL[f], "blurb": FAMILY_BLURB[f], "kinds": k} for f, k in KINDS.items()],
        "models": [{"name": m.name, "role": m.role} for m, _ in ms],
        "ask_enabled": bool(ms), "ask_disabled_reason": why or None,
        "password_required": bool(settings().get("APP_PASSWORD")),
        "max_model_calls_per_hour": max_calls(), "repo_url": REPO_URL,
    }


@app.post("/api/tasks")
def generate(req: GenerateRequest):
    _valid(req.family, req.set_seed, 0)
    if req.kind != "any" and req.kind not in KINDS[req.family]:
        raise HTTPException(422, f"unknown question type {req.kind!r} for {req.family}")
    start = random.randrange(1, 9_000_000)
    for index in range(start, start + 600):
        if req.kind == "any" or task_at(req.family, req.set_seed, index).kind == req.kind:
            return task_payload(req.family, req.set_seed, index)
    raise HTTPException(404, "no task of that type found; try again")


@app.get("/api/tasks/{family}/{set_seed}/{index}")
def get_task(family: str, set_seed: int, index: int):
    _valid(family, set_seed, index)
    return task_payload(family, set_seed, index)


@app.get("/api/tasks/{family}/{set_seed}/{index}/image.png")
def task_image(family: str, set_seed: int, index: int):
    _valid(family, set_seed, index)
    return Response(task_at(family, set_seed, index).image, media_type="image/png",
                    headers={"Cache-Control": "public, max-age=86400, immutable"})


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@app.post("/api/ask")
def ask(req: AskRequest, request: Request, x_demo_password: str | None = Header(default=None)):
    _valid(req.family, req.set_seed, req.index)
    ms, why = configured_models()
    if not ms:
        raise HTTPException(503, "No model is configured on this server. " + why)
    password = settings().get("APP_PASSWORD")
    if password and not (x_demo_password and hmac.compare_digest(x_demo_password, password)):
        raise HTTPException(401, "Wrong or missing demo password")
    chosen = [(m, c) for m, c in ms if m.name in set(req.models)]
    if len(chosen) != len(set(req.models)):
        raise HTTPException(422, "unknown model requested")
    ok, left = limiter.take(client_ip(request), len(chosen), max_calls())
    if not ok:
        raise HTTPException(429, f"Request limit reached: {left} model requests left this hour")
    task = task_at(req.family, req.set_seed, req.index)

    def one(pair):
        m, client = pair
        a = _ask(client, m, task)
        correct, parsed = (False, None) if a["error"] else grade(task, a["reply"])
        return {"model": m.name, "role": m.role, "correct": correct, "parsed": parsed, **a}

    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        replies = list(pool.map(one, chosen))
    return {"task_id": task.task_id, "answer": task.answer, "replies": replies, "remaining_this_hour": left}


# ------------------------------------------------------------------ results
@lru_cache
def submitted():
    tasks = {t.task_id: t for t in load_all(SETS)}
    rows = [json.loads(line) for line in (RESULTS / "results.jsonl").read_text().splitlines()]
    return tasks, rows


def _tally(rows, key):
    out: dict = {}
    for r in rows:
        cell = out.setdefault(key(r), {}).setdefault(r["model"], {"correct": 0, "total": 0})
        cell["correct"] += r["correct"]
        cell["total"] += 1
    return out


@app.get("/api/results/summary")
def results_summary():
    tasks, rows = submitted()
    models = sorted({r["model"] for r in rows})
    overall = _tally(rows, lambda r: "all")["all"]
    by_family = _tally(rows, lambda r: r["family"])
    by_kind = _tally(rows, lambda r: r["kind"])
    dials = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        t = tasks[r["task_id"]]
        for f, v in t.factors.items():
            if f in HIDDEN_DIALS:
                continue
            cell = dials[(t.family, f)][_band(f, v)].setdefault(r["model"], {"correct": 0, "total": 0})
            cell["correct"] += r["correct"]
            cell["total"] += 1
    dial_list = []
    for (family, factor), bands in sorted(dials.items()):
        if len(bands) < 2:
            continue
        dial_list.append({"family": family, "factor": factor, "label": factor.replace("_", " "),
                          "bands": [{"band": b, "results": bands[b]} for b in sorted(bands, key=_order)]})
    return {
        "tasks": len(tasks), "replies": len(rows), "errors": sum(1 for r in rows if r["error"]), "models": models,
        "overall": overall,
        "by_family": [{"family": f, "label": FAMILY_LABEL[f], "results": by_family[f]} for f in sorted(by_family)],
        "by_kind": [{"kind": k, "family": next(f for f, ks in KINDS.items() if k in ks), "results": by_kind[k]}
                    for k in sorted(by_kind)],
        "dials": dial_list,
    }


@app.get("/api/results/tasks")
def results_tasks():
    tasks, rows = submitted()
    replies: dict = {}
    for r in rows:
        replies.setdefault(r["task_id"], {})[r["model"]] = {
            "correct": r["correct"], "reply": r["reply"], "parsed": r["parsed"], "error": r["error"],
            "seconds": r["seconds"]}
    return [{"id": t.task_id, "family": t.family, "kind": t.kind, "question": t.question, "options": t.options,
             "answer": t.answer, "answer_type": t.answer_type,
             "factors": {k: v for k, v in t.factors.items() if k not in HIDDEN_DIALS},
             "image_url": f"/api/results/tasks/{t.task_id}/image.png", "replies": replies.get(t.task_id, {})}
            for t in sorted(tasks.values(), key=lambda t: t.task_id)]


@app.get("/api/results/tasks/{task_id}/image.png")
def results_image(task_id: str):
    tasks, _ = submitted()
    if task_id not in tasks:  # only known ids: never a path from the client
        raise HTTPException(404, "unknown task")
    return FileResponse(SETS / task_id / "image.png", media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})

