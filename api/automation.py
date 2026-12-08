"""Scheduled runs and webhooks.

Schedules start a run on a task set at fixed times (UTC): every hour, day or
week. A missed time (the worker was down) is not made up: the schedule runs
once, then at its next time. A start is skipped, with the reason recorded,
when the schedule's previous run is still going, its task set or a connection
is no longer usable, or the organisation is at a limit.

When a scheduled run finishes, its checks run: a minimum accuracy per model
and the largest drop allowed from the schedule's previous completed run
(compared task by task, with an exact McNemar test, as on the run page).

Webhooks receive events as signed JSON POSTs:

  X-VTF-Event: run.finished
  X-VTF-Delivery: 123              (the same on every retry: deliveries are at least once)
  X-VTF-Timestamp: 1765000000
  X-VTF-Signature: sha256=<hex HMAC-SHA256 of "<timestamp>.<body>" with the webhook's secret>

A delivery that fails (no 2xx answer within 10 seconds) is retried after 1, 5
and 30 minutes, 2 and 6 hours, then given up. Every attempt checks the address
as model endpoints are checked (no loopback, metadata or, unless allowed,
private addresses) and does not follow redirects.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session

from api import crypto, netcheck
from api.db import is_postgres, session, utcnow
from api.models import AuditEvent, Connection, Organization, Run, RunResult, Schedule, TaskSet, Webhook, WebhookDelivery
from api.summary import mcnemar_p, wilson

log = logging.getLogger("vtf.automation")

EVENTS = {
    "run.finished": "A run stopped: completed, cancelled, failed or at its token budget",
    "run.checks_failed": "A scheduled run failed its checks (minimum accuracy or largest drop)",
    "task_set.finished": "A task set was built, or failed to build",
}
RETRY_AFTER = (60, 300, 1800, 7200, 21600)  # seconds before attempts 2..6
TIMEOUT = 10.0
LEASE = timedelta(minutes=5)  # a delivery being sent is not picked up again meanwhile
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


# ------------------------------------------------------------------ timing
def next_time(every: str, minute: int, hour: int, weekday: int, after: datetime) -> datetime:
    """The first scheduled time strictly after `after` (naive UTC)."""
    base = after.replace(second=0, microsecond=0)
    if every == "hour":
        t = base.replace(minute=minute)
        return t if t > after else t + timedelta(hours=1)
    t = base.replace(hour=hour, minute=minute)
    if every == "day":
        return t if t > after else t + timedelta(days=1)
    if every == "week":
        t += timedelta(days=(weekday - t.weekday()) % 7)
        return t if t > after else t + timedelta(days=7)
    raise ValueError(f"unknown frequency {every!r}")


def describe(sc: Schedule) -> str:
    at = f"{sc.hour:02d}:{sc.minute:02d} UTC"
    if sc.every == "hour":
        return f"every hour at :{sc.minute:02d}"
    if sc.every == "day":
        return f"every day at {at}"
    return f"every {WEEKDAYS[sc.weekday]} at {at}"


# --------------------------------------------------------------- schedules
def start_scheduled(s: Session, sc: Schedule) -> Run | None:
    """Start the schedule's run now, or record why not. The caller commits."""
    from fastapi import HTTPException

    from api.platform import launch_run

    def skip(why: str) -> None:
        sc.last_error = why
        s.add(AuditEvent(org_id=sc.org_id, actor=f"schedule #{sc.id}", action="schedule.skipped",
                         target=f"{sc.name}: {why}"[:300]))
        log.info("schedule %s skipped: %s", sc.id, why)

    prev = s.get(Run, sc.last_run_id) if sc.last_run_id else None
    if prev is not None and prev.status in ("queued", "running"):
        skip(f"its previous run #{prev.id} is still {prev.status}")
        return None
    ts = s.get(TaskSet, sc.task_set_id)
    if ts is None or ts.org_id != sc.org_id or ts.status != "ready":
        skip("its task set is not ready")
        return None
    conns = [s.get(Connection, cid) for cid in sc.connection_ids]
    if any(c is None or c.org_id != sc.org_id or c.archived for c in conns):
        skip("one of its connections was archived or removed")
        return None
    try:
        run = launch_run(s, ts, conns, f"{sc.name} · {utcnow():%Y-%m-%d %H:%M} UTC", sc.repeats, sc.temperature,
                         sc.max_input_tokens, sc.created_by, schedule_id=sc.id)
    except HTTPException as exc:
        skip(str(exc.detail))
        return None
    sc.last_run_id, sc.last_error = run.id, None
    s.add(AuditEvent(org_id=sc.org_id, actor=f"schedule #{sc.id}", action="run.started",
                     target=f"#{run.id} {run.name}"[:300]))
    return run


def tick_schedules(now: datetime | None = None, limit: int = 20) -> int:
    """Start every schedule that is due. Returns how many were due."""
    now = now or utcnow()
    with session() as s:
        q = (select(Schedule).where(Schedule.enabled.is_(True), Schedule.next_run_at <= now)
             .order_by(Schedule.next_run_at).limit(limit))
        if is_postgres():
            q = q.with_for_update(skip_locked=True)
        due = list(s.scalars(q))
        for sc in due:
            sc.next_run_at = next_time(sc.every, sc.minute, sc.hour, sc.weekday, now)
            start_scheduled(s, sc)
        s.commit()
        return len(due)


# ------------------------------------------------------------------ checks
def _tallies(s: Session, run_id: int) -> dict[str, dict]:
    rows = s.execute(select(RunResult.model, func.count(RunResult.id),
                            func.coalesce(func.sum(case((RunResult.correct, 1), else_=0)), 0))
                     .where(RunResult.run_id == run_id).group_by(RunResult.model)).all()
    out = {}
    for model, total, correct in rows:
        low, high = wilson(int(correct), total)
        out[model] = {"correct": int(correct), "total": total, "accuracy": round(int(correct) / total, 4) if total else None,
                      "low": low, "high": high}
    return out


def _outcomes(s: Session, run_id: int) -> dict:
    return {(m, f, i, a): c for m, f, i, a, c in s.execute(
        select(RunResult.model, RunResult.family, RunResult.task_index, RunResult.attempt, RunResult.correct)
        .where(RunResult.run_id == run_id))}


def run_checks(s: Session, run: Run, sc: Schedule) -> dict:
    checks: list[dict] = []

    def add(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})

    add("Run finished", run.status == "completed", f"status {run.status}")
    now = _tallies(s, run.id)
    if sc.min_accuracy is not None:
        for model, t in sorted(now.items()):
            acc = t["accuracy"] or 0.0
            add(f"Accuracy of {model}", acc >= sc.min_accuracy,
                f"{acc:.1%} (range {t['low']:.1%}–{t['high']:.1%}); at least {sc.min_accuracy:.1%} required")
    baseline = None
    if sc.max_drop is not None:
        baseline = s.scalar(select(Run).where(
            Run.schedule_id == sc.id, Run.id < run.id, Run.status == "completed",
            Run.task_set_id == run.task_set_id).order_by(Run.id.desc()).limit(1))
        if baseline is not None:
            before = _tallies(s, baseline.id)
            b_out, n_out = _outcomes(s, baseline.id), _outcomes(s, run.id)
            for model, t in sorted(now.items()):
                if model not in before or not before[model]["total"]:
                    continue
                after, was = t["accuracy"] or 0.0, before[model]["accuracy"] or 0.0
                drop = was - after
                worse = sum(1 for k, c in n_out.items() if k[0] == model and k in b_out and b_out[k] and not c)
                better = sum(1 for k, c in n_out.items() if k[0] == model and k in b_out and c and not b_out[k])
                p = mcnemar_p(worse, better)
                add(f"Change of {model}", drop <= sc.max_drop,
                    f"{was:.1%} in run #{baseline.id} → {after:.1%} "
                    f"({(after - was) * 100:+.1f} pts; at most {sc.max_drop * 100:.1f} pts drop allowed); "
                    f"{worse} tasks worse, {better} better, p={p}: "
                    + ("unlikely to be chance" if p < 0.05 else "could be chance"))
    return {"passed": all(c["passed"] for c in checks), "checks": checks,
            "baseline_run_id": baseline.id if baseline is not None else None}


# ------------------------------------------------------------------ events
def public_url() -> str:
    from api import mailer
    return mailer._setting("PUBLIC_URL").rstrip("/")


def emit(s: Session, org_id: int, event: str, data: dict, text: str) -> int:
    """Queue the event for every enabled webhook of the organisation that wants
    it. The caller commits. Returns how many deliveries were queued."""
    hooks = [h for h in s.scalars(select(Webhook).where(Webhook.org_id == org_id, Webhook.enabled.is_(True)))
             if event in (h.events or [])]
    for h in hooks:
        s.add(WebhookDelivery(webhook_id=h.id, event=event, payload={"data": data, "text": text}))
    return len(hooks)


def run_data(s: Session, run: Run) -> dict:
    base = public_url()
    return {"run": {"id": run.id, "name": run.name, "status": run.status, "task_set_id": run.task_set_id,
                    "schedule_id": run.schedule_id, "total": run.total, "done": run.done, "correct": run.correct,
                    "errors": run.errors, "accuracy": round(run.correct / run.done, 4) if run.done else None,
                    "error": run.error, "finished_at": run.finished_at.isoformat() + "Z" if run.finished_at else None,
                    "url": f"{base}/console/runs/{run.id}" if base else None},
            "models": _tallies(s, run.id), "checks": run.checks}


def run_finished(run_id: int) -> None:
    """After a run stops: its checks if a schedule started it, then events."""
    with session() as s:
        run = s.get(Run, run_id)
        if run is None or run.status in ("queued", "running"):
            return
        sc = s.get(Schedule, run.schedule_id) if run.schedule_id else None
        if sc is not None and (sc.min_accuracy is not None or sc.max_drop is not None):
            run.checks = run_checks(s, run, sc)
        data = run_data(s, run)
        models = ", ".join(f"{m} {t['accuracy']:.1%}" for m, t in sorted(data["models"].items())
                           if t["accuracy"] is not None)
        link = f" {data['run']['url']}" if data["run"]["url"] else ""
        emit(s, run.org_id, "run.finished", data,
             f"Run #{run.id} {run.name}: {run.status.replace('_', ' ')}" + (f", {models}" if models else "")
             + (f", {run.errors} failed requests" if run.errors else "") + "." + link)
        if run.checks and not run.checks["passed"]:
            failed = "; ".join(f"{c['name']}: {c['detail']}" for c in run.checks["checks"] if not c["passed"])
            emit(s, run.org_id, "run.checks_failed", data, f"⚠️ Run #{run.id} {run.name} failed its checks: {failed}.{link}")
        s.commit()


def task_set_finished(set_id: int) -> None:
    with session() as s:
        ts = s.get(TaskSet, set_id)
        if ts is None or ts.status == "building":
            return
        data = {"task_set": {"id": ts.id, "name": ts.name, "status": ts.status, "tasks": len(ts.items or []),
                             "checked": ts.checked, "rejected": ts.rejected, "error": ts.error, "sweep": ts.sweep}}
        text = (f"Task set #{ts.id} {ts.name}: ready, {len(ts.items or [])} tasks." if ts.status == "ready"
                else f"Task set #{ts.id} {ts.name} failed to build: {ts.error}")
        emit(s, ts.org_id, "task_set.finished", data, text)
        s.commit()


# ---------------------------------------------------------------- delivery
class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a 3xx is an answer, not a new address to call


_opener = urllib.request.build_opener(_NoRedirects)


def post(url: str, body: bytes, headers: dict) -> tuple[int, str]:
    """Send one request. Returns (HTTP status, start of the answer)."""
    req = urllib.request.Request(url, data=body, method="POST", headers=headers)
    try:
        with _opener.open(req, timeout=TIMEOUT) as r:
            return r.status, r.read(300).decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(300).decode(errors="replace")


def sign(secret: str, timestamp: int, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def envelope(d: WebhookDelivery, org: Organization | None) -> dict:
    return {"id": d.id, "event": d.event, "created_at": d.created_at.isoformat() + "Z",
            "organisation": {"id": org.id, "name": org.name} if org else None, **d.payload}


def attempt(s: Session, d: WebhookDelivery, hook: Webhook) -> bool:
    """Send a delivery once and record the outcome. The caller commits."""
    now = utcnow()
    d.attempts += 1
    try:
        netcheck.check_endpoint(hook.url)
        full = envelope(d, s.get(Organization, hook.org_id))
        body = json.dumps({"text": full["text"]} if hook.format == "slack" else full).encode()
        ts = int(time.time())
        code, answer = post(hook.url, body, {
            "Content-Type": "application/json", "User-Agent": "VisualTaskFactory-Webhook/1",
            "X-VTF-Event": d.event, "X-VTF-Delivery": str(d.id), "X-VTF-Timestamp": str(ts),
            "X-VTF-Signature": sign(crypto.decrypt(hook.secret_encrypted), ts, body)})
        d.response_code = code
        ok = 200 <= code < 300
        d.error = None if ok else f"HTTP {code}: {answer[:200]}"
    except netcheck.EndpointBlocked as exc:
        ok, d.error = False, str(exc)
    except (OSError, ValueError) as exc:  # refused, timed out, bad address...
        ok, d.error = False, f"{type(exc).__name__}: {exc}"[:300]
    if ok:
        d.status, d.delivered_at = "delivered", now
    elif d.attempts > len(RETRY_AFTER):
        d.status = "failed"
    else:
        d.status, d.next_attempt_at = "pending", now + timedelta(seconds=RETRY_AFTER[d.attempts - 1])
    hook.last_status, hook.last_error, hook.last_delivery_at = ("delivered" if ok else "failed"), d.error, now
    return ok


def deliver_due(limit: int = 20) -> int:
    """Send deliveries that are due. Returns how many were attempted."""
    now = utcnow()
    with session() as s:
        q = (select(WebhookDelivery).where(WebhookDelivery.status == "pending", WebhookDelivery.next_attempt_at <= now)
             .order_by(WebhookDelivery.id).limit(limit))
        if is_postgres():
            q = q.with_for_update(skip_locked=True)
        batch = list(s.scalars(q))
        for d in batch:
            d.next_attempt_at = now + LEASE
        ids = [d.id for d in batch]
        s.commit()
    for did in ids:
        with session() as s:
            d = s.get(WebhookDelivery, did)
            hook = s.get(Webhook, d.webhook_id) if d else None
            if d is None or hook is None or not hook.enabled:
                if d is not None:
                    d.status, d.error = "failed", "the webhook was turned off"
                    s.commit()
                continue
            attempt(s, d, hook)
            s.commit()
    return len(ids)


def tick() -> None:
    """The worker calls this every few seconds."""
    tick_schedules()
    deliver_due()


def housekeeping(s: Session, now: datetime) -> int:
    return s.execute(delete(WebhookDelivery).where(WebhookDelivery.created_at < now - timedelta(days=30))).rowcount


def new_secret() -> str:
    return "whsec_" + secrets.token_urlsafe(32)


def url_hint(url: str) -> str:
    """The address without its path, which can itself be a secret (Slack)."""
    parts = urlsplit(url)
    tail = parts.path.rstrip("/")[-4:]
    return f"{parts.scheme}://{parts.netloc}/…{tail}" if parts.path.strip("/") else f"{parts.scheme}://{parts.netloc}"
