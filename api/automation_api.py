"""The schedules and webhooks API, under /api/v1.

Schedules start runs, so members manage them. Webhooks send the
organisation's results to outside addresses, so admins manage them; a webhook's
address and secret are shown only when it is created.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from api import automation, crypto, limits, netcheck
from api.auth import DB, Actor, Admin, Member, Viewer, audit
from api.db import utcnow
from api.models import Connection, Run, Schedule, TaskSet, Webhook, WebhookDelivery
from api.platform import _own, _time, run_out

router = APIRouter(prefix="/api/v1")


# --------------------------------------------------------------- schedules
class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    task_set_id: int
    connection_ids: list[int] = Field(min_length=1, max_length=10)
    repeats: int = Field(default=1, ge=1, le=5)
    temperature: float | None = Field(default=0.0, ge=0, le=2)
    max_input_tokens: int | None = Field(default=None, ge=1)
    every: Literal["hour", "day", "week"] = "day"
    minute: int = Field(default=0, ge=0, le=59)
    hour: int = Field(default=3, ge=0, le=23)
    weekday: int = Field(default=0, ge=0, le=6)  # 0 = Monday
    min_accuracy: float | None = Field(default=None, ge=0, le=1)
    max_drop: float | None = Field(default=None, ge=0, le=1)
    enabled: bool = True


class SchedulePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    task_set_id: int | None = None
    connection_ids: list[int] | None = Field(default=None, min_length=1, max_length=10)
    repeats: int | None = Field(default=None, ge=1, le=5)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_input_tokens: int | None = Field(default=None, ge=1)
    every: Literal["hour", "day", "week"] | None = None
    minute: int | None = Field(default=None, ge=0, le=59)
    hour: int | None = Field(default=None, ge=0, le=23)
    weekday: int | None = Field(default=None, ge=0, le=6)
    min_accuracy: float | None = Field(default=None, ge=0, le=1)
    max_drop: float | None = Field(default=None, ge=0, le=1)
    enabled: bool | None = None


def _check_targets(db: Session, actor: Actor, task_set_id: int, connection_ids: list[int]) -> None:
    _own(db, actor, TaskSet, task_set_id)
    for cid in connection_ids:
        if _own(db, actor, Connection, cid).archived:
            raise HTTPException(409, "An archived connection cannot be used")


def schedule_out(sc: Schedule, db: Session) -> dict:
    ts = db.get(TaskSet, sc.task_set_id)
    names = {c.id: c.name for c in db.scalars(select(Connection).where(Connection.id.in_(sc.connection_ids)))}
    last = db.get(Run, sc.last_run_id) if sc.last_run_id else None
    return {"id": sc.id, "name": sc.name, "task_set": {"id": sc.task_set_id, "name": ts.name if ts else None},
            "connections": [{"id": c, "name": names.get(c, f"#{c}")} for c in sc.connection_ids],
            "repeats": sc.repeats, "temperature": sc.temperature, "max_input_tokens": sc.max_input_tokens,
            "every": sc.every, "minute": sc.minute, "hour": sc.hour, "weekday": sc.weekday,
            "when": automation.describe(sc), "min_accuracy": sc.min_accuracy, "max_drop": sc.max_drop,
            "enabled": sc.enabled, "next_run_at": _time(sc.next_run_at) if sc.enabled else None,
            "last_run": run_out(last, db) if last else None, "last_error": sc.last_error,
            "created_at": _time(sc.created_at)}


@router.get("/schedules")
def list_schedules(actor: Viewer, db: DB):
    rows = db.scalars(select(Schedule).where(Schedule.org_id == actor.org_id).order_by(Schedule.id))
    return [schedule_out(sc, db) for sc in rows]


@router.post("/schedules", status_code=201)
def create_schedule(req: ScheduleIn, actor: Member, request: Request, db: DB):
    cap = limits.setting("ORG_MAX_SCHEDULES")
    if cap and db.scalar(select(func.count(Schedule.id)).where(Schedule.org_id == actor.org_id)) >= cap:
        raise limits.too_many(f"Your organisation has {cap} schedules, the limit; remove one first")
    ids = list(dict.fromkeys(req.connection_ids))
    _check_targets(db, actor, req.task_set_id, ids)
    sc = Schedule(org_id=actor.org_id, **req.model_dump(exclude={"connection_ids"}), connection_ids=ids,
                  created_by=actor.user_id)
    sc.next_run_at = automation.next_time(sc.every, sc.minute, sc.hour, sc.weekday, utcnow())
    db.add(sc)
    db.flush()
    audit(db, actor, "schedule.created", f"#{sc.id} {sc.name}: {automation.describe(sc)}", request=request)
    db.commit()
    return schedule_out(sc, db)


@router.get("/schedules/{schedule_id}")
def get_schedule(schedule_id: int, actor: Viewer, db: DB):
    return schedule_out(_own(db, actor, Schedule, schedule_id), db)


@router.patch("/schedules/{schedule_id}")
def update_schedule(schedule_id: int, req: SchedulePatch, actor: Member, request: Request, db: DB):
    sc = _own(db, actor, Schedule, schedule_id)
    changes = req.model_dump(exclude_unset=True)
    if "connection_ids" in changes:
        changes["connection_ids"] = list(dict.fromkeys(changes["connection_ids"]))
    if {"task_set_id", "connection_ids"} & changes.keys():
        _check_targets(db, actor, changes.get("task_set_id", sc.task_set_id),
                       changes.get("connection_ids", sc.connection_ids))
    for k, v in changes.items():
        if v is None and k not in ("temperature", "max_input_tokens", "min_accuracy", "max_drop"):
            continue  # only these can be cleared
        setattr(sc, k, v)
    if {"every", "minute", "hour", "weekday", "enabled"} & changes.keys():
        sc.next_run_at = automation.next_time(sc.every, sc.minute, sc.hour, sc.weekday, utcnow())
    audit(db, actor, "schedule.updated", f"#{sc.id} {sc.name}: {', '.join(sorted(changes)) or 'nothing'}",
          request=request)
    db.commit()
    return schedule_out(sc, db)


@router.delete("/schedules/{schedule_id}", status_code=204)
def delete_schedule(schedule_id: int, actor: Member, request: Request, db: DB):
    sc = _own(db, actor, Schedule, schedule_id)
    audit(db, actor, "schedule.deleted", f"#{sc.id} {sc.name}", request=request)
    db.delete(sc)  # its runs stay
    db.commit()


@router.post("/schedules/{schedule_id}/run-now")
def run_schedule_now(schedule_id: int, actor: Member, db: DB):
    """Start the schedule's run now; its regular times are unchanged."""
    sc = _own(db, actor, Schedule, schedule_id)
    run = automation.start_scheduled(db, sc)
    db.commit()
    if run is None:
        raise HTTPException(409, f"Not started: {sc.last_error}")
    return run_out(run, db)


# ---------------------------------------------------------------- webhooks
def _check_url(url: str) -> str:
    url = url.strip()
    scheme = url.split("://", 1)[0].lower() if "://" in url else ""
    if scheme not in ("https", "http"):
        raise HTTPException(422, "The address must start with https://")
    if scheme == "http" and not netcheck.private_allowed():
        raise HTTPException(422, "The address must use https:// (the payload and its signature are sent in it)")
    try:
        netcheck.check_endpoint(url)
    except netcheck.EndpointBlocked as exc:
        raise HTTPException(422, str(exc)) from None
    return url


def _valid_events(v: list[str] | None) -> list[str] | None:
    if v is None:
        return v
    unknown = sorted(set(v) - set(automation.EVENTS))
    if unknown:
        raise ValueError(f"unknown events: {', '.join(unknown)}; choose from {', '.join(automation.EVENTS)}")
    return sorted(set(v))


class WebhookIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=8, max_length=2000)
    events: list[str] = Field(min_length=1)
    format: Literal["json", "slack"] = "json"

    _events = field_validator("events")(_valid_events)


class WebhookPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    url: str | None = Field(default=None, min_length=8, max_length=2000)
    events: list[str] | None = Field(default=None, min_length=1)
    format: Literal["json", "slack"] | None = None
    enabled: bool | None = None

    _events = field_validator("events")(_valid_events)


def webhook_out(h: Webhook) -> dict:
    return {"id": h.id, "name": h.name, "url_hint": automation.url_hint(h.url), "events": h.events,
            "format": h.format, "enabled": h.enabled, "last_status": h.last_status, "last_error": h.last_error,
            "last_delivery_at": _time(h.last_delivery_at), "created_at": _time(h.created_at)}


@router.get("/webhooks/events")
def webhook_events(actor: Viewer):
    return [{"id": k, "description": v} for k, v in automation.EVENTS.items()]


@router.get("/webhooks")
def list_webhooks(actor: Admin, db: DB):
    return [webhook_out(h) for h in db.scalars(select(Webhook).where(Webhook.org_id == actor.org_id).order_by(Webhook.id))]


@router.post("/webhooks", status_code=201)
def create_webhook(req: WebhookIn, actor: Admin, request: Request, db: DB):
    cap = limits.setting("ORG_MAX_WEBHOOKS")
    if cap and db.scalar(select(func.count(Webhook.id)).where(Webhook.org_id == actor.org_id)) >= cap:
        raise limits.too_many(f"Your organisation has {cap} webhooks, the limit; remove one first")
    secret = automation.new_secret()
    h = Webhook(org_id=actor.org_id, name=req.name.strip(), url=_check_url(req.url), events=req.events,
                format=req.format, secret_encrypted=crypto.encrypt(secret), created_by=actor.user_id)
    db.add(h)
    db.flush()
    audit(db, actor, "webhook.created", f"#{h.id} {h.name} → {automation.url_hint(h.url)}", request=request)
    db.commit()
    return {**webhook_out(h), "secret": secret}  # shown once


@router.patch("/webhooks/{webhook_id}")
def update_webhook(webhook_id: int, req: WebhookPatch, actor: Admin, request: Request, db: DB):
    h = _own(db, actor, Webhook, webhook_id)
    changes = {k: v for k, v in req.model_dump(exclude_unset=True).items() if v is not None}
    if "url" in changes:
        changes["url"] = _check_url(changes["url"])
    for k, v in changes.items():
        setattr(h, k, v)
    audit(db, actor, "webhook.updated", f"#{h.id} {h.name}: {', '.join(sorted(changes)) or 'nothing'}",
          request=request)
    db.commit()
    return webhook_out(h)


@router.delete("/webhooks/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: int, actor: Admin, request: Request, db: DB):
    h = _own(db, actor, Webhook, webhook_id)
    db.execute(delete(WebhookDelivery).where(WebhookDelivery.webhook_id == h.id))
    audit(db, actor, "webhook.deleted", f"#{h.id} {h.name}", request=request)
    db.delete(h)
    db.commit()


@router.post("/webhooks/{webhook_id}/rotate-secret")
def rotate_webhook_secret(webhook_id: int, actor: Admin, request: Request, db: DB):
    h = _own(db, actor, Webhook, webhook_id)
    secret = automation.new_secret()
    h.secret_encrypted = crypto.encrypt(secret)
    audit(db, actor, "webhook.secret_rotated", f"#{h.id} {h.name}", request=request)
    db.commit()
    return {**webhook_out(h), "secret": secret}


@router.post("/webhooks/{webhook_id}/test")
def test_webhook(webhook_id: int, actor: Admin, db: DB):
    """Send a ping event now and say what the address answered."""
    h = _own(db, actor, Webhook, webhook_id)
    d = WebhookDelivery(webhook_id=h.id, event="ping",
                        payload={"data": {"webhook": {"id": h.id, "name": h.name}},
                                 "text": f"Test from Visual Task Factory: webhook \"{h.name}\" works."})
    db.add(d)
    db.flush()
    ok = automation.attempt(db, d, h)
    d.status = "delivered" if ok else "failed"  # a test is not retried
    db.commit()
    return {"ok": ok, "response_code": d.response_code, "error": d.error}


def delivery_out(d: WebhookDelivery) -> dict:
    return {"id": d.id, "event": d.event, "status": d.status, "attempts": d.attempts,
            "response_code": d.response_code, "error": d.error, "created_at": _time(d.created_at),
            "delivered_at": _time(d.delivered_at),
            "next_attempt_at": _time(d.next_attempt_at) if d.status == "pending" else None}


@router.get("/webhooks/{webhook_id}/deliveries")
def webhook_deliveries(webhook_id: int, actor: Admin, db: DB):
    h = _own(db, actor, Webhook, webhook_id)
    rows = db.scalars(select(WebhookDelivery).where(WebhookDelivery.webhook_id == h.id)
                      .order_by(WebhookDelivery.id.desc()).limit(50))
    return [delivery_out(d) for d in rows]


@router.post("/webhooks/{webhook_id}/deliveries/{delivery_id}/retry")
def retry_delivery(webhook_id: int, delivery_id: int, actor: Admin, db: DB):
    h = _own(db, actor, Webhook, webhook_id)
    d = db.get(WebhookDelivery, delivery_id)
    if d is None or d.webhook_id != h.id:
        raise HTTPException(404, "No such delivery")
    d.status, d.next_attempt_at = "pending", utcnow()
    db.commit()
    return delivery_out(d)
