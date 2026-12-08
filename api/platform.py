"""The client platform API under /api/v1: model connections, task sets and runs.

Every route works in the caller's current organisation (see api/auth.py).
Viewers can read; members can also build task sets and start and manage runs
and test connections; admins can also add and remove connections.
"""

from __future__ import annotations

import csv
import io
import os
import time

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from api import crypto, limits, netcheck, runner
from api.auth import DB, Actor, Admin, Member, Viewer, audit
from api.catalog import DRAW_LOCK, KINDS
from api.db import utcnow
from api.models import Connection, Run, RunResult, TaskSet
from api.summary import consistency, summarize, sweep_summary
from vtf.generate import build
from vtf.grading import GRADER_VERSION, grade
from vtf.sweeps import STRIDE, SWEEPS
from vtf.task import GENERATOR_VERSION

MAX_PER_FAMILY = 500
TEST_TASK = ("charts", 2026, 1)  # a small bar chart whose answer is known


router = APIRouter(prefix="/api/v1")


def _own(db: Session, actor: Actor, model, obj_id: int):
    obj = db.get(model, obj_id)
    if obj is None or obj.org_id != actor.org_id:
        raise HTTPException(404, f"No such {model.__name__.lower()}")
    return obj


def _time(t):
    return t.isoformat() + "Z" if t else None


# ---------------------------------------------------------------- connections
class ConnectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    endpoint: str = Field(min_length=8, max_length=500)
    model: str = Field(min_length=1, max_length=200)
    api_key: str = Field(min_length=1, max_length=2000)
    input_price_per_mtok: float | None = Field(default=None, ge=0)
    output_price_per_mtok: float | None = Field(default=None, ge=0)

    @field_validator("endpoint")
    @classmethod
    def _http(cls, v: str) -> str:
        if not v.strip().startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return runner.normalize_endpoint(v)


def connection_out(c: Connection) -> dict:
    return {"id": c.id, "name": c.name, "endpoint": c.endpoint, "model": c.model, "key_hint": c.key_hint,
            "input_price_per_mtok": c.input_price_per_mtok, "output_price_per_mtok": c.output_price_per_mtok,
            "last_test_ok": c.last_test_ok, "last_test_detail": c.last_test_detail,
            "last_tested_at": _time(c.last_tested_at), "created_at": _time(c.created_at)}


@router.get("/connections")
def list_connections(actor: Viewer, db: DB):
    rows = db.scalars(select(Connection).where(Connection.org_id == actor.org_id, Connection.archived.is_(False))
                      .order_by(Connection.id))
    return [connection_out(c) for c in rows]


@router.post("/connections", status_code=201)
def create_connection(req: ConnectionIn, actor: Admin, request: Request, db: DB):
    try:
        netcheck.check_endpoint(req.endpoint)
    except netcheck.EndpointBlocked as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        encrypted = crypto.encrypt(req.api_key.strip())
    except crypto.SecretKeyMissing as exc:
        raise HTTPException(503, str(exc)) from exc
    c = Connection(org_id=actor.org_id, name=req.name.strip(), endpoint=req.endpoint, model=req.model.strip(),
                   key_encrypted=encrypted, key_hint=crypto.hint(req.api_key.strip()),
                   input_price_per_mtok=req.input_price_per_mtok, output_price_per_mtok=req.output_price_per_mtok,
                   created_by=actor.user_id)
    db.add(c)
    audit(db, actor, "connection.created", f"{c.name} ({c.model})", request=request)
    db.commit()
    return connection_out(c)


@router.delete("/connections/{conn_id}", status_code=204)
def archive_connection(conn_id: int, actor: Admin, request: Request, db: DB):
    """Archived, not deleted: past runs still name it."""
    c = _own(db, actor, Connection, conn_id)
    c.archived = True
    audit(db, actor, "connection.removed", c.name, request=request)
    db.commit()
    return Response(status_code=204)


@router.post("/connections/{conn_id}/test")
def test_connection(conn_id: int, actor: Member, db: DB):
    """Ask one known task and report whether the model answered, and correctly."""
    c = _own(db, actor, Connection, conn_id)
    try:
        netcheck.check_endpoint(c.endpoint)
    except netcheck.EndpointBlocked as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        model = runner.model_for(c)
    except crypto.SecretKeyMissing as exc:
        raise HTTPException(503, str(exc)) from exc
    family, set_seed, index = TEST_TASK
    with DRAW_LOCK:
        task = build(family, set_seed, index)
    started = time.monotonic()
    answer = runner._ask(runner.make_client(model), model, task)
    if answer["error"]:
        ok, detail = False, answer["error"][:500]
    else:
        correct, _parsed = grade(task, answer["reply"])
        ok = True
        detail = (f"Answered in {time.monotonic() - started:.1f}s"
                  + (", correctly." if correct else ", but wrongly (the connection works)."))
    c.last_test_ok, c.last_test_detail, c.last_tested_at = ok, detail, utcnow()
    db.commit()
    return {"ok": ok, "detail": detail, "reply": answer["reply"][-300:]}


# ------------------------------------------------------------------ task sets
class TaskSetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    families: list[str] = Field(min_length=1)
    kinds: list[str] = Field(default_factory=list)
    per_family: int = Field(ge=1, le=MAX_PER_FAMILY)
    set_seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    profile: str = Field(default="standard", pattern="^(standard|hard)$")
    # A controlled sweep (see GET /api/meta "sweeps"): families must be the
    # sweep's family, and per_family counts base tasks, each drawn at every level.
    sweep: str | None = Field(default=None, max_length=40)

    @field_validator("sweep")
    @classmethod
    def _sweep(cls, v: str | None) -> str | None:
        if v and v not in SWEEPS:
            raise ValueError(f"unknown sweep: choose from {', '.join(SWEEPS)}")
        return v or None

    @field_validator("families")
    @classmethod
    def _families(cls, v: list[str]) -> list[str]:
        unknown = sorted(set(v) - set(KINDS))
        if unknown:
            raise ValueError(f"unknown families: {', '.join(unknown)}")
        return [f for f in KINDS if f in v]

    @field_validator("kinds")
    @classmethod
    def _kinds(cls, v: list[str]) -> list[str]:
        known = {k for ks in KINDS.values() for k in ks}
        unknown = sorted(set(v) - known)
        if unknown:
            raise ValueError(f"unknown question types: {', '.join(unknown)}")
        return sorted(set(v))


def task_set_out(ts: TaskSet) -> dict:
    return {"id": ts.id, "name": ts.name, "set_seed": ts.set_seed, "generator": ts.generator, "profile": ts.profile,
            "families": ts.families, "kinds": ts.kinds, "per_family": ts.per_family, "status": ts.status,
            "sweep": ts.sweep, "sweep_label": SWEEPS[ts.sweep].label if ts.sweep in SWEEPS else None,
            "tasks": len(ts.items or []), "checked": ts.checked, "rejected": ts.rejected, "error": ts.error,
            "created_at": _time(ts.created_at)}


def _task_query(ts: TaskSet) -> str:
    """The query string that rebuilds a set's tasks at /api/tasks/..."""
    return f"generator={ts.generator}&profile={ts.profile}" + (f"&sweep={ts.sweep}" if ts.sweep else "")


def _level_label(ts: TaskSet):
    """For a sweep set: the dial and level of a task index, e.g. "blur 1.2"."""
    sweep = SWEEPS.get(ts.sweep or "")

    def label(index: int) -> str:
        if sweep is None:
            return ""
        level = index // STRIDE
        value = sweep.values[level] if level < len(sweep.values) else "?"
        shown = ("on" if value else "off") if isinstance(value, bool) else f"{value}{sweep.unit}"
        return f"{sweep.dial.replace('_', ' ')} {shown}"
    return label


@router.get("/task-sets")
def list_task_sets(actor: Viewer, db: DB):
    rows = db.scalars(select(TaskSet).where(TaskSet.org_id == actor.org_id).order_by(TaskSet.id.desc()))
    return [task_set_out(ts) for ts in rows]


@router.post("/task-sets", status_code=201)
def create_task_set(req: TaskSetIn, actor: Member, db: DB):
    if req.sweep and req.families != [SWEEPS[req.sweep].family]:
        raise HTTPException(422, f"A {req.sweep} sweep is drawn from {SWEEPS[req.sweep].family} only")
    if req.kinds and not any(set(req.kinds) & set(KINDS[f]) for f in req.families):
        raise HTTPException(422, "None of the chosen question types belongs to the chosen families")
    limits.check_new_set(db, actor.org_id)
    seed = req.set_seed if req.set_seed is not None else int.from_bytes(os.urandom(4), "big") % 2**31
    ts = TaskSet(org_id=actor.org_id, name=req.name.strip(), set_seed=seed, generator=GENERATOR_VERSION, profile=req.profile,
                 families=req.families, kinds=req.kinds, per_family=req.per_family, sweep=req.sweep,
                 created_by=actor.user_id)
    db.add(ts)
    db.flush()
    runner.enqueue(db, "build_set", ts.id)
    db.commit()
    return task_set_out(ts)


@router.get("/task-sets/{set_id}")
def get_task_set(set_id: int, actor: Viewer, db: DB):
    return task_set_out(_own(db, actor, TaskSet, set_id))


@router.get("/task-sets/{set_id}/tasks")
def task_set_tasks(set_id: int, actor: Viewer, db: DB, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    ts = _own(db, actor, TaskSet, set_id)
    items = ts.items or []
    q = _task_query(ts)
    page = [{"family": f, "index": i, "kind": k, "task_id": f"{f}-{i:04d}",
             "image_url": f"/api/tasks/{f}/{ts.set_seed}/{i}/image.png?{q}",
             "detail_url": f"/api/tasks/{f}/{ts.set_seed}/{i}?{q}"} for f, i, k in items[offset:offset + limit]]
    return {"total": len(items), "offset": offset, "items": page}


# ----------------------------------------------------------------------- runs
class EstimateIn(BaseModel):
    task_set_id: int
    connection_ids: list[int] = Field(min_length=1, max_length=10)
    repeats: int = Field(default=1, ge=1, le=5)  # asks per task and model


class RunIn(EstimateIn):
    name: str = Field(default="", max_length=200)
    max_input_tokens: int | None = Field(default=None, ge=1)
    # 0 (the default) for the most repeatable answers; None leaves the
    # provider's default, so repeated asks show how much the answers vary.
    temperature: float | None = Field(default=0.0, ge=0, le=2)


def _run_inputs(req: EstimateIn, actor: Actor, db: Session) -> tuple[TaskSet, list[Connection]]:
    ts = _own(db, actor, TaskSet, req.task_set_id)
    if ts.status != "ready":
        raise HTTPException(409, "The task set is not ready yet")
    ids = list(dict.fromkeys(req.connection_ids))
    conns = [_own(db, actor, Connection, cid) for cid in ids]
    if any(c.archived for c in conns):
        raise HTTPException(409, "An archived connection cannot be used")
    return ts, conns


def run_out(r: Run, db: Session) -> dict:
    names = {c.id: c.name for c in db.scalars(select(Connection).where(Connection.id.in_(r.connection_ids)))}
    return {"id": r.id, "name": r.name, "task_set_id": r.task_set_id, "status": r.status,
            "connections": [{"id": cid, "name": names.get(cid, f"#{cid}")} for cid in r.connection_ids],
            "total": r.total, "done": r.done, "correct": r.correct, "errors": r.errors,
            "accuracy": round(r.correct / r.done, 4) if r.done else None,
            "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "max_input_tokens": r.max_input_tokens, "repeats": r.repeats, "temperature": r.temperature,
            "estimate": r.estimate, "grader": r.grader,
            "schedule_id": r.schedule_id, "checks": r.checks,
            "cancel_requested": r.cancel_requested, "error": r.error, "created_at": _time(r.created_at),
            "started_at": _time(r.started_at), "finished_at": _time(r.finished_at)}


@router.post("/runs/estimate")
def estimate_run(req: EstimateIn, actor: Viewer, db: DB):
    ts, conns = _run_inputs(req, actor, db)
    return runner.estimate(len(ts.items) * req.repeats, conns)


def launch_run(db: Session, ts: TaskSet, conns: list[Connection], name: str, repeats: int = 1,
               temperature: float | None = 0.0, max_input_tokens: int | None = None,
               created_by: int | None = None, schedule_id: int | None = None) -> Run:
    """Check the organisation's limits, create the run and queue it. The caller
    commits. Raises HTTPException (429) when a limit is reached."""
    asks = len(ts.items or []) * repeats
    limits.check_new_run(db, ts.org_id, asks * len(conns))
    run = Run(org_id=ts.org_id, task_set_id=ts.id, name=name.strip() or f"{ts.name} run",
              connection_ids=[c.id for c in conns], total=asks * len(conns), repeats=repeats,
              temperature=temperature, max_input_tokens=max_input_tokens,
              estimate=runner.estimate(asks, conns),
              grader=GRADER_VERSION, created_by=created_by, schedule_id=schedule_id)
    db.add(run)
    db.flush()
    runner.enqueue(db, "run", run.id)
    return run


@router.post("/runs", status_code=201)
def create_run(req: RunIn, actor: Member, request: Request, db: DB):
    ts, conns = _run_inputs(req, actor, db)
    run = launch_run(db, ts, conns, req.name, req.repeats, req.temperature, req.max_input_tokens, actor.user_id)
    audit(db, actor, "run.started", f"#{run.id} {run.name}", request=request)
    db.commit()
    return run_out(run, db)


@router.get("/runs")
def list_runs(actor: Viewer, db: DB):
    rows = db.scalars(select(Run).where(Run.org_id == actor.org_id).order_by(Run.id.desc()).limit(200))
    return [run_out(r, db) for r in rows]


@router.get("/runs/{run_id}")
def get_run(run_id: int, actor: Viewer, db: DB):
    return run_out(_own(db, actor, Run, run_id), db)


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: int, actor: Member, request: Request, db: DB):
    r = _own(db, actor, Run, run_id)
    stopped_now = r.status == "queued"
    if stopped_now:
        r.status, r.finished_at = "cancelled", utcnow()
    r.cancel_requested = True
    audit(db, actor, "run.cancelled", f"#{r.id} {r.name}", request=request)
    db.commit()
    if stopped_now:  # a running run sends its event when the worker stops it
        runner._after("run_finished", r.id)
    return run_out(r, db)


@router.post("/runs/{run_id}/resume")
def resume_run(run_id: int, actor: Member, db: DB):
    """Carry on a cancelled, budget-stopped or failed run. Replies already
    stored are kept; with retry_errors, failed requests are asked again."""
    return _restart(_own(db, actor, Run, run_id), db, retry_errors=False)


@router.post("/runs/{run_id}/retry-errors")
def retry_errors(run_id: int, actor: Member, db: DB):
    return _restart(_own(db, actor, Run, run_id), db, retry_errors=True)


def _restart(r: Run, db: Session, retry_errors: bool) -> dict:
    if r.status in ("queued", "running"):
        raise HTTPException(409, "The run is still going")
    if r.status == "completed" and not retry_errors:
        raise HTTPException(409, "The run is complete")
    limits.check_new_run(db, r.org_id, 0)  # counts toward the runs going at once, not the daily requests
    if retry_errors:
        for row in db.scalars(select(RunResult).where(RunResult.run_id == r.id, RunResult.error.is_not(None))):
            db.delete(row)
        db.flush()
    over = r.max_input_tokens is not None and r.input_tokens >= r.max_input_tokens
    if r.status == "budget_stopped" and over and not retry_errors:
        raise HTTPException(409, "The run reached its token budget: raise it first")
    r.status, r.cancel_requested, r.error, r.finished_at = "queued", False, None, None
    runner.enqueue(db, "run", r.id)
    db.commit()
    return run_out(r, db)


class BudgetIn(BaseModel):
    max_input_tokens: int | None = Field(default=None, ge=1)


@router.patch("/runs/{run_id}")
def set_budget(run_id: int, req: BudgetIn, actor: Member, db: DB):
    r = _own(db, actor, Run, run_id)
    r.max_input_tokens = req.max_input_tokens
    db.commit()
    return run_out(r, db)


def _result_rows(db: Session, run_id: int):
    return db.scalars(select(RunResult).where(RunResult.run_id == run_id).order_by(RunResult.id))


@router.get("/runs/{run_id}/summary")
def run_summary(run_id: int, actor: Viewer, db: DB):
    r = _own(db, actor, Run, run_id)
    results = list(_result_rows(db, r.id))
    rows = ({"model": x.model, "family": x.family, "kind": x.kind, "correct": x.correct, "error": x.error,
             "factors": x.factors} for x in results)
    out = {"run": run_out(r, db), **summarize(rows)}
    ts = db.get(TaskSet, r.task_set_id)
    if ts is not None and ts.sweep:
        out["sweep"] = sweep_summary(({"model": x.model, "task_index": x.task_index, "attempt": x.attempt,
                                       "correct": x.correct} for x in results), ts.sweep)
    if (r.repeats or 1) > 1:
        out["consistency"] = consistency({"model": x.model, "family": x.family, "task_index": x.task_index,
                                          "correct": x.correct, "parsed": x.parsed, "error": x.error} for x in results)
    return out


@router.get("/runs/{run_id}/results")
def run_results(run_id: int, actor: Viewer, db: DB, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                model: str | None = None, family: str | None = None, outcome: str | None = None):
    r = _own(db, actor, Run, run_id)
    ts = db.get(TaskSet, r.task_set_id)
    q = select(RunResult).where(RunResult.run_id == r.id)
    if model:
        q = q.where(RunResult.model == model)
    if family:
        q = q.where(RunResult.family == family)
    if outcome == "correct":
        q = q.where(RunResult.correct.is_(True))
    elif outcome == "wrong":
        q = q.where(RunResult.correct.is_(False), RunResult.error.is_(None))
    elif outcome == "error":
        q = q.where(RunResult.error.is_not(None))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(RunResult.family, RunResult.task_index, RunResult.model, RunResult.attempt)
                      .offset(offset).limit(limit))
    gen = _task_query(ts)
    level = _level_label(ts)
    items = [{"task_id": f"{x.family}-{x.task_index:04d}", "family": x.family, "kind": x.kind, "model": x.model,
              "attempt": x.attempt, **({"level": level(x.task_index)} if ts.sweep else {}),
              "question": x.question, "answer": x.answer, "reply": x.reply, "parsed": x.parsed,
              "correct": x.correct, "error": x.error, "seconds": x.seconds, "input_tokens": x.input_tokens,
              "output_tokens": x.output_tokens, "grader": x.grader,
              "image_url": f"/api/tasks/{x.family}/{ts.set_seed}/{x.task_index}/image.png?{gen}"} for x in rows]
    return {"total": total, "offset": offset, "items": items}


@router.get("/runs/{run_id}/export.csv")
def export_csv(run_id: int, actor: Viewer, db: DB):
    r = _own(db, actor, Run, run_id)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["task_id", "family", "kind", "model", "attempt", "question", "answer", "reply", "parsed", "correct",
                "error", "seconds", "input_tokens", "output_tokens", "grader"])
    for x in _result_rows(db, r.id):
        w.writerow([f"{x.family}-{x.task_index:04d}", x.family, x.kind, x.model, x.attempt, x.question, x.answer,
                    x.reply, x.parsed, x.correct, x.error or "", x.seconds, x.input_tokens, x.output_tokens,
                    x.grader])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="run-{r.id}.csv"'})
