"""The background work: building task sets and carrying out evaluation runs.

Both are resumable. A set is built from scratch each time (its items follow
from its settings). A run skips every (model, task) pair that already has a
row, so a worker that stops mid-run loses nothing, and a reply is never asked
for twice. A failed request is stored and counted as wrong, as in the CLI.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError

from api import crypto, netcheck, usage
from api.catalog import DRAW_LOCK, KINDS
from api.db import session, utcnow
from api.models import Connection, Job, Run, RunResult, TaskSet
from vtf.evaluate import Model, _ask
from vtf.generate import build
from vtf.grading import GRADER_VERSION, grade
from vtf.sweeps import STRIDE
from vtf.sweeps import get as get_sweep
from vtf.validate import check

log = logging.getLogger("vtf.runner")

WORKERS = int(os.environ.get("RUN_WORKERS", "6"))
SCAN_FACTOR = 80  # indices tried per wanted task before giving up on a question-type filter
STOP_CHECK_SECONDS = 2.0  # how often a run re-reads its cancel flag and budget

# Measured on the submitted run (about 760 input tokens per task, image included);
# output is small because answers are a number, date or label.
EST_INPUT_TOKENS_PER_TASK = 770
EST_OUTPUT_TOKENS_PER_TASK = 30


class JobFailed(Exception):
    """A failure that retrying will not fix: the job is marked failed at once."""


def enqueue(s, kind: str, target_id: int) -> Job:
    job = Job(kind=kind, target_id=target_id)
    s.add(job)
    return job


def normalize_endpoint(endpoint: str) -> str:
    endpoint = endpoint.strip().rstrip("/")
    return endpoint if endpoint.endswith("/v1") else endpoint + "/v1"


def model_for(conn: Connection) -> Model:
    return Model(f"connection-{conn.id}", conn.model, normalize_endpoint(conn.endpoint),
                 crypto.decrypt(conn.key_encrypted))


def make_client(model: Model):
    """The API client for a model; tests replace this."""
    from openai import OpenAI

    return OpenAI(base_url=model.endpoint, api_key=model.key, timeout=120, max_retries=0)


def estimate(tasks: int, conns: list[Connection]) -> dict:
    per_model = []
    for c in conns:
        tin, tout = tasks * EST_INPUT_TOKENS_PER_TASK, tasks * EST_OUTPUT_TOKENS_PER_TASK
        cost = None
        if c.input_price_per_mtok is not None and c.output_price_per_mtok is not None:
            cost = round(tin / 1e6 * c.input_price_per_mtok + tout / 1e6 * c.output_price_per_mtok, 4)
        per_model.append({"connection_id": c.id, "model": c.model, "requests": tasks,
                          "input_tokens": tin, "output_tokens": tout, "cost": cost})
    costs = [m["cost"] for m in per_model]
    return {"requests": tasks * len(conns), "input_tokens": sum(m["input_tokens"] for m in per_model),
            "output_tokens": sum(m["output_tokens"] for m in per_model),
            "cost": round(sum(costs), 4) if costs and all(c is not None for c in costs) else None,
            "per_model": per_model}


# ------------------------------------------------------------------ task sets
def build_set(set_id: int, beat: Callable[[], None] = lambda: None) -> None:
    _build_set(set_id, beat)
    _after("task_set_finished", set_id)


def _build_set(set_id: int, beat: Callable[[], None]) -> None:
    with session() as s:
        ts = s.get(TaskSet, set_id)
        if ts is None:
            raise JobFailed(f"task set {set_id} does not exist")
        if ts.sweep:
            items, checked, rejected = _build_sweep(ts, beat)
            ts.items, ts.checked, ts.rejected, ts.status, ts.error = items, checked, rejected, "ready", None
            usage.meter(s, ts.org_id, {"tasks_checked": checked, "tasks_built": len(items)})
            s.commit()
            return
        wanted = set(ts.kinds or [])
        items: list[list] = []
        checked = rejected = 0
        for family in ts.families:
            family_kinds = wanted & set(KINDS[family])
            if wanted and not family_kinds:
                continue
            found = index = 0
            while found < ts.per_family:
                if index >= ts.per_family * SCAN_FACTOR:
                    raise JobFailed(f"could not find {ts.per_family} {family} tasks of the chosen question types")
                with DRAW_LOCK:
                    task = build(family, ts.set_seed, index, ts.generator, ts.profile)
                task_index, index = index, index + 1
                if family_kinds and task.kind not in family_kinds:
                    continue
                checked += 1
                with DRAW_LOCK:
                    results = check(task, ts.set_seed, ts.generator, ts.profile)
                if all(r.passed for r in results):
                    items.append([family, task_index, task.kind])
                    found += 1
                else:
                    rejected += 1  # never shown to a model
                beat()
        ts.items, ts.checked, ts.rejected, ts.status, ts.error = items, checked, rejected, "ready", None
        usage.meter(s, ts.org_id, {"tasks_checked": checked, "tasks_built": len(items)})
        s.commit()


def _build_sweep(ts: TaskSet, beat: Callable[[], None]) -> tuple[list[list], int, int]:
    """A base task joins the set only if it passes every check at every level
    (and, with question types chosen, is of one of them at every level), so
    each level has the same base tasks."""
    sweep = get_sweep(ts.sweep)
    family, wanted = sweep.family, set(ts.kinds or [])
    items: list[list] = []
    checked = rejected = found = base = 0
    while found < ts.per_family:
        if base >= ts.per_family * SCAN_FACTOR:
            raise JobFailed(f"could not find {ts.per_family} {family} tasks of the chosen question types "
                            "that pass at every level")
        level_items, ok, tested = [], True, False
        for level in range(len(sweep.values)):
            index = level * STRIDE + base
            with DRAW_LOCK:
                task = build(family, ts.set_seed, index, ts.generator, ts.profile, ts.sweep)
            if wanted and task.kind not in wanted:
                ok = False
                break
            tested = True
            with DRAW_LOCK:
                results = check(task, ts.set_seed, ts.generator, ts.profile, ts.sweep)
            if not all(r.passed for r in results):
                ok = False
                rejected += 1
                break
            level_items.append([family, index, task.kind])
        base += 1
        checked += tested  # base tasks checked (at one level or more)
        if ok:
            items.extend(level_items)
            found += 1
        beat()
    return items, checked, rejected


# ----------------------------------------------------------------------- runs
def execute_run(run_id: int, beat: Callable[[], None] = lambda: None) -> None:
    with session() as s:
        run = s.get(Run, run_id)
        if run is None:
            raise JobFailed(f"run {run_id} does not exist")
        if run.status in ("completed", "cancelled", "budget_stopped"):
            return
        ts = s.get(TaskSet, run.task_set_id)
        if ts is None or ts.status != "ready" or not ts.items:
            raise JobFailed("the run's task set is not ready")
        conns = [s.get(Connection, cid) for cid in run.connection_ids]
        if any(c is None for c in conns):
            raise JobFailed("a model connection of this run no longer exists")
        run.status, run.started_at = "running", run.started_at or utcnow()
        s.commit()
        done = {tuple(row) for row in s.execute(
            select(RunResult.connection_id, RunResult.family, RunResult.task_index, RunResult.attempt)
            .where(RunResult.run_id == run_id))}
        items, set_seed, generator, profile, sweep = list(ts.items), ts.set_seed, ts.generator, ts.profile, ts.sweep
        repeats, temperature = max(1, run.repeats or 1), run.temperature
        org_id = run.org_id

    try:
        for c in conns:
            netcheck.check_endpoint(c.endpoint)
        models = {c.id: model_for(c) for c in conns}
    except (crypto.SecretKeyMissing, netcheck.EndpointBlocked) as exc:
        raise JobFailed(str(exc)) from exc
    clients = {cid: make_client(m) for cid, m in models.items()}

    stop = threading.Event()
    state = {"reason": None, "checked_at": 0.0}

    def should_stop() -> bool:
        if stop.is_set():
            return True
        now = time.monotonic()
        if now - state["checked_at"] < STOP_CHECK_SECONDS:
            return False
        state["checked_at"] = now
        with session() as s:
            r = s.get(Run, run_id)
            if r.cancel_requested:
                state["reason"] = "cancelled"
            elif r.max_input_tokens is not None and r.input_tokens >= r.max_input_tokens:
                state["reason"] = "budget_stopped"
        if state["reason"]:
            stop.set()
        return stop.is_set()

    def record(cid: int, attempt: int, task, answer: dict, correct: bool, parsed) -> None:
        row = RunResult(
            run_id=run_id, connection_id=cid, model=models[cid].name, family=task.family, kind=task.kind,
            task_index=int(task.task_id.rsplit("-", 1)[1]), attempt=attempt, question=task.question, answer=task.answer,
            reply=answer["reply"], parsed=parsed, correct=correct, error=answer["error"],
            seconds=answer["seconds"], input_tokens=answer["input_tokens"], output_tokens=answer["output_tokens"],
            grader=GRADER_VERSION, factors=task.factors)
        with session() as s:
            s.add(row)
            try:
                s.flush()
            except IntegrityError:  # already recorded by a previous attempt
                s.rollback()
                return
            s.execute(update(Run).where(Run.id == run_id).values(
                done=Run.done + 1, correct=Run.correct + int(correct), errors=Run.errors + int(bool(answer["error"])),
                input_tokens=Run.input_tokens + (answer["input_tokens"] or 0),
                output_tokens=Run.output_tokens + (answer["output_tokens"] or 0)))
            usage.meter(s, org_id, {"model_requests": 1, "model_errors": int(bool(answer["error"])),
                                    "input_tokens": answer["input_tokens"] or 0,
                                    "output_tokens": answer["output_tokens"] or 0})
            s.commit()

    def work(item: list) -> None:
        family, index, _kind = item
        todo = [(cid, a) for a in range(repeats) for cid in models if (cid, family, index, a) not in done]
        if not todo or should_stop():
            return
        with DRAW_LOCK:
            task = build(family, set_seed, index, generator, profile, sweep)
        for cid, attempt in todo:
            if should_stop():
                return
            answer = _ask(clients[cid], models[cid], task, temperature)
            correct, parsed = (False, None) if answer["error"] else grade(task, answer["reply"])
            record(cid, attempt, task, answer, correct, parsed)
        beat()

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(work, items))

    with session() as s:
        run = s.get(Run, run_id)
        # Exact totals from the rows themselves, whatever earlier attempts counted.
        n, ok, errs, tin, tout = s.execute(select(
            func.count(RunResult.id), func.coalesce(func.sum(case((RunResult.correct, 1), else_=0)), 0),
            func.count(RunResult.error), func.coalesce(func.sum(RunResult.input_tokens), 0),
            func.coalesce(func.sum(RunResult.output_tokens), 0)).where(RunResult.run_id == run_id)).one()
        run.done, run.correct, run.errors, run.input_tokens, run.output_tokens = n, int(ok), errs, int(tin), int(tout)
        run.status = state["reason"] or "completed"
        run.finished_at = utcnow()
        s.commit()
    _after(automation_hook="run_finished", target_id=run_id)


def mark_failed(job: Job, message: str) -> None:
    """Record a job's failure on the set or run it was for."""
    with session() as s:
        target = s.get(TaskSet if job.kind == "build_set" else Run, job.target_id)
        if target is not None:
            target.status, target.error = "failed", message[:2000]
            if isinstance(target, Run):
                target.finished_at = utcnow()
            s.commit()
    _after("task_set_finished" if job.kind == "build_set" else "run_finished", job.target_id)


def _after(automation_hook: str, target_id: int) -> None:
    """Checks and webhook events once a set or run stops. Never fails the job."""
    from api import automation

    try:
        getattr(automation, automation_hook)(target_id)
    except Exception:
        log.exception("%s for %s failed", automation_hook, target_id)
