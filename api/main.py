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
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from api import ops
from api.auth import router as auth_router
from api.automation_api import router as automation_router
from api.catalog import CHECK_LABEL, DRAW_LOCK, FAMILY_BLURB, FAMILY_LABEL, HIDDEN_DIALS, KINDS
from api.controls import router as controls_router
from api.limits import Limiter
from api.org import router as org_router
from api.platform import router as platform_router
from api.sso import router as sso_router
from api.sso import settings_router as sso_settings_router
from api.summary import summarize
from api.usage import router as usage_router
from vtf.evaluate import _ask, models_from_env, read_env
from vtf.generate import build
from vtf.grading import grade
from vtf.profiles import PROFILES
from vtf.sweeps import SWEEPS
from vtf.sweeps import split as split_index
from vtf.task import GENERATOR_VERSION, PROFILES_SINCE, Task, load_all
from vtf.validate import check

ROOT = Path(__file__).resolve().parent.parent
# Frozen task sets with a model run: shown on the Results and Explorer pages.
RELEASES = {
    "v1": {"label": "v1 · standard", "blurb": "The submitted set: 300 tasks, seed 2026, standard difficulty."},
    "v2": {"label": "v2 · hard", "blurb": "300 tasks, seed 2027, hard profile: longer charts and invoices, "
                                          "tilt and noise, crowded scenes, close values and colours."},
}


def release(name: str) -> tuple[Path, Path]:
    if name not in RELEASES or not (ROOT / "results" / name / "results.jsonl").exists():
        raise HTTPException(404, f"no results for set {name!r}")
    return ROOT / "sets" / name, ROOT / "results" / name
REPO_URL = "https://github.com/yatishpatelds/visual-task-factory"

app = FastAPI(title="Visual Task Factory API", version="1.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(auth_router)
app.include_router(org_router)
app.include_router(platform_router)
app.include_router(automation_router)
app.include_router(sso_router)
app.include_router(controls_router)
app.include_router(usage_router)
app.include_router(sso_settings_router)
app.include_router(ops.router)
app.middleware("http")(ops.metrics_middleware)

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


limiter = Limiter()


# -------------------------------------------------------------------- tasks
@lru_cache(maxsize=512)
def task_at(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION,
            profile: str = "standard", sweep: str = "") -> Task:
    with DRAW_LOCK:
        return build(family, set_seed, index, generator, profile, sweep or None)


@lru_cache(maxsize=512)
def checks_for(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION,
               profile: str = "standard", sweep: str = "") -> tuple:
    task = task_at(family, set_seed, index, generator, profile, sweep)
    with DRAW_LOCK:
        return tuple(check(task, set_seed, generator, profile, sweep or None))


def _valid_generator(generator: int, profile: str = "standard") -> None:
    if not 1 <= generator <= GENERATOR_VERSION:
        raise HTTPException(422, f"generator must be between 1 and {GENERATOR_VERSION}")
    if profile not in PROFILES:
        raise HTTPException(422, f"profile must be one of {', '.join(PROFILES)}")
    if profile != "standard" and generator < PROFILES_SINCE:
        raise HTTPException(422, f"generator {generator} has only the standard profile")


def _valid_sweep(family: str, index: int, sweep: str) -> None:
    if not sweep:
        return
    if sweep not in SWEEPS:
        raise HTTPException(422, f"unknown sweep {sweep!r}")
    if SWEEPS[sweep].family != family:
        raise HTTPException(422, f"sweep {sweep!r} is for {SWEEPS[sweep].family}")
    if split_index(index)[0] >= len(SWEEPS[sweep].values):
        raise HTTPException(422, "index out of range for this sweep")


def _valid(family: str, set_seed: int, index: int) -> None:
    if family not in KINDS:
        raise HTTPException(404, f"unknown family {family!r}")
    if not (0 <= set_seed < 2**31 and 0 <= index < 10**9):
        raise HTTPException(422, "set seed or index out of range")


def task_query(generator: int = GENERATOR_VERSION, profile: str = "standard", sweep: str = "") -> str:
    """The query string that rebuilds a task by older rules, another profile or in a sweep."""
    params = ([f"generator={generator}"] if generator != GENERATOR_VERSION else []) + \
        ([f"profile={profile}"] if profile != "standard" else []) + ([f"sweep={sweep}"] if sweep else [])
    return "?" + "&".join(params) if params else ""


def image_url(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION,
              profile: str = "standard", sweep: str = "") -> str:
    return f"/api/tasks/{family}/{set_seed}/{index}/image.png" + task_query(generator, profile, sweep)


def task_payload(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION,
                 profile: str = "standard", sweep: str = "") -> dict:
    t = task_at(family, set_seed, index, generator, profile, sweep)
    return {
        "id": t.task_id, "family": family, "family_label": FAMILY_LABEL[family], "kind": t.kind,
        "set_seed": set_seed, "index": index, "seed": t.seed, "generator": generator, "profile": profile,
        **({"sweep": sweep} if sweep else {}),
        "question": t.question, "options": t.options, "prompt": t.prompt(),
        "answer": t.answer, "answer_type": t.answer_type, "tolerance": t.tolerance,
        "factors": {k: v for k, v in t.factors.items() if k not in HIDDEN_DIALS},
        "image_url": image_url(family, set_seed, index, generator, profile, sweep),
        "checks": [{"name": r.name, "label": CHECK_LABEL.get(r.name, r.name), "passed": r.passed, "detail": r.detail}
                   for r in checks_for(family, set_seed, index, generator, profile, sweep)],
    }


class GenerateRequest(BaseModel):
    family: str
    kind: str = "any"
    set_seed: int = Field(2026, ge=0, lt=2**31)
    profile: str = Field("standard", pattern="^(standard|hard)$")


class AskRequest(BaseModel):
    family: str
    set_seed: int = Field(ge=0, lt=2**31)
    index: int = Field(ge=0, lt=10**9)
    profile: str = Field("standard", pattern="^(standard|hard)$")
    models: list[str] = Field(min_length=1, max_length=8)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/meta")
def meta():
    ms, why = configured_models()
    return {
        "families": [{"id": f, "label": FAMILY_LABEL[f], "blurb": FAMILY_BLURB[f], "kinds": k} for f, k in KINDS.items()],
        "sweeps": [{"id": i, "family": w.family, "label": w.label, "dial": w.dial, "values": list(w.values),
                    "unit": w.unit, "paired": w.paired} for i, w in SWEEPS.items()],
        "models": [{"name": m.name, "role": m.role} for m, _ in ms],
        "ask_enabled": bool(ms), "ask_disabled_reason": why or None,
        "password_required": bool(settings().get("APP_PASSWORD")),
        "max_model_calls_per_hour": max_calls(), "repo_url": REPO_URL, "profiles": list(PROFILES),
    }


@app.post("/api/tasks")
def generate(req: GenerateRequest):
    _valid(req.family, req.set_seed, 0)
    if req.kind != "any" and req.kind not in KINDS[req.family]:
        raise HTTPException(422, f"unknown question type {req.kind!r} for {req.family}")
    start = random.randrange(1, 9_000_000)
    for index in range(start, start + 600):
        if req.kind == "any" or task_at(req.family, req.set_seed, index, GENERATOR_VERSION, req.profile).kind == req.kind:
            return task_payload(req.family, req.set_seed, index, GENERATOR_VERSION, req.profile)
    raise HTTPException(404, "no task of that type found; try again")


@app.get("/api/tasks/{family}/{set_seed}/{index}")
def get_task(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION, profile: str = "standard",
             sweep: str = ""):
    _valid(family, set_seed, index)
    _valid_generator(generator, profile)
    _valid_sweep(family, index, sweep)
    return task_payload(family, set_seed, index, generator, profile, sweep)


@app.get("/api/tasks/{family}/{set_seed}/{index}/image.png")
def task_image(family: str, set_seed: int, index: int, generator: int = GENERATOR_VERSION,
               profile: str = "standard", sweep: str = ""):
    _valid(family, set_seed, index)
    _valid_generator(generator, profile)
    _valid_sweep(family, index, sweep)
    return Response(task_at(family, set_seed, index, generator, profile, sweep).image, media_type="image/png",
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
    task = task_at(req.family, req.set_seed, req.index, GENERATOR_VERSION, req.profile)

    def one(pair):
        m, client = pair
        a = _ask(client, m, task)
        correct, parsed = (False, None) if a["error"] else grade(task, a["reply"])
        return {"model": m.name, "role": m.role, "correct": correct, "parsed": parsed, **a}

    with ThreadPoolExecutor(max_workers=len(chosen)) as pool:
        replies = list(pool.map(one, chosen))
    return {"task_id": task.task_id, "answer": task.answer, "replies": replies, "remaining_this_hour": left}


# ------------------------------------------------------------------ results
SetName = Annotated[str, Query(alias="set")]


@lru_cache
def submitted(name: str = "v1"):
    sets, results = release(name)
    tasks = {t.task_id: t for t in load_all(sets)}
    rows = [json.loads(line) for line in (results / "results.jsonl").read_text().splitlines()]
    return tasks, rows


@app.get("/api/results/sets")
def results_sets():
    return [{"id": k, **v} for k, v in RELEASES.items() if (ROOT / "results" / k / "results.jsonl").exists()]


@app.get("/api/results/summary")
def results_summary(set_name: SetName = "v1"):
    tasks, rows = submitted(set_name)
    summary = summarize({**r, "factors": tasks[r["task_id"]].factors} for r in rows)
    return {"tasks": len(tasks), "set": set_name, **summary}


@app.get("/api/results/tasks")
def results_tasks(set_name: SetName = "v1"):
    tasks, rows = submitted(set_name)
    replies: dict = {}
    for r in rows:
        replies.setdefault(r["task_id"], {})[r["model"]] = {
            "correct": r["correct"], "reply": r["reply"], "parsed": r["parsed"], "error": r["error"],
            "seconds": r["seconds"]}
    return [{"id": t.task_id, "family": t.family, "kind": t.kind, "question": t.question, "options": t.options,
             "answer": t.answer, "answer_type": t.answer_type,
             "factors": {k: v for k, v in t.factors.items() if k not in HIDDEN_DIALS},
             "image_url": f"/api/results/tasks/{t.task_id}/image.png" + ("" if set_name == "v1" else f"?set={set_name}"),
             "replies": replies.get(t.task_id, {})}
            for t in sorted(tasks.values(), key=lambda t: t.task_id)]


@app.get("/api/results/tasks/{task_id}/image.png")
def results_image(task_id: str, set_name: SetName = "v1"):
    tasks, _ = submitted(set_name)
    if task_id not in tasks:  # only known ids: never a path from the client
        raise HTTPException(404, "unknown task")
    return FileResponse(release(set_name)[0] / task_id / "image.png", media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})


ops.init_error_tracking("api")  # last: it reads settings() above
