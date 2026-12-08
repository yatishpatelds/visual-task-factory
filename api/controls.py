"""Security controls for audits (SOC 2-style): who is signed in where, ending
sessions, an organisation's session policy, and exports of the audit log and
of who has access, for periodic access reviews.

Every change here is recorded in the audit log, and so is every export.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from api.auth import DB, Admin, Owner, Viewer, audit
from api.db import utcnow
from api.models import ApiToken, AuditEvent, Membership, Organization, User, UserSession
from api.org import _check_role_change, _membership, _time

router = APIRouter(prefix="/api/v1")

EXPORT_MAX_ROWS = 100_000
IDLE_RANGE = (15, 7 * 24 * 60)  # minutes
MAX_RANGE = (1, 14 * 24)  # hours: sessions never last more than 14 days anyway


def safe_cell(value):
    """A CSV cell a spreadsheet will not run as a formula (OWASP CSV injection)."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def csv_response(header: list[str], rows, filename: str) -> Response:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(header)
    for row in rows:
        w.writerow([safe_cell(v) for v in row])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ------------------------------------------------------------- sessions
def _session_out(s: UserSession, org_names: dict[int, str], current: int | None) -> dict:
    return {"id": s.id, "organisation": org_names.get(s.org_id), "ip": s.ip, "user_agent": s.user_agent,
            "signed_in_at": _time(s.created_at), "last_seen_at": _time(s.last_seen_at),
            "expires_at": _time(s.expires_at), "sso": s.sso_org_id is not None, "current": s.id == current}


def _need_browser(actor) -> None:
    if actor.user_id is None:
        raise HTTPException(400, "Only a signed-in person has sessions")


@router.get("/auth/sessions")
def my_sessions(actor: Viewer, db: DB):
    """The browsers signed in to your account, in every organisation."""
    _need_browser(actor)
    rows = list(db.scalars(select(UserSession).where(UserSession.user_id == actor.user_id)
                           .order_by(UserSession.last_seen_at.desc())))
    names = dict(db.execute(select(Organization.id, Organization.name)
                            .where(Organization.id.in_({s.org_id for s in rows}))).all())
    now = utcnow()
    return [_session_out(s, names, actor.session_id) for s in rows if s.expires_at > now]


@router.delete("/auth/sessions/{session_id}", status_code=204)
def end_my_session(session_id: int, actor: Viewer, request: Request, db: DB):
    _need_browser(actor)
    s = db.get(UserSession, session_id)
    if s is None or s.user_id != actor.user_id:
        raise HTTPException(404, "No such session")
    db.delete(s)
    audit(db, actor, "session.ended", f"session #{session_id} ({s.ip or 'unknown address'})", request=request)
    db.commit()
    return Response(status_code=204)


@router.post("/auth/sessions/end-others")
def end_my_other_sessions(actor: Viewer, request: Request, db: DB):
    _need_browser(actor)
    ended = 0
    for s in db.scalars(select(UserSession).where(UserSession.user_id == actor.user_id,
                                                  UserSession.id != actor.session_id)):
        db.delete(s)
        ended += 1
    audit(db, actor, "session.ended_others", f"{ended} session(s)", request=request)
    db.commit()
    return {"ended": ended}


@router.post("/org/members/{user_id}/sign-out")
def sign_member_out(user_id: int, actor: Admin, request: Request, db: DB):
    """End a member's browser sessions in this organisation (for example when a
    laptop is lost). Their sessions in other organisations are not this
    organisation's to end."""
    m = _membership(db, actor, user_id)
    _check_role_change(actor, m.role, m.role)  # admins and owners: owners only
    ended = 0
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user_id,
                                                  UserSession.org_id == actor.org_id)):
        db.delete(s)
        ended += 1
    audit(db, actor, "member.signed_out", f"{db.get(User, user_id).email}: {ended} session(s)", request=request)
    db.commit()
    return {"ended": ended}


# --------------------------------------------------------------- policy
class PolicyIn(BaseModel):
    session_idle_minutes: int | None = Field(default=None, ge=IDLE_RANGE[0], le=IDLE_RANGE[1])
    session_max_hours: int | None = Field(default=None, ge=MAX_RANGE[0], le=MAX_RANGE[1])


def _policy_out(org: Organization) -> dict:
    return {"session_idle_minutes": org.session_idle_minutes, "session_max_hours": org.session_max_hours,
            "limits": {"idle_minutes": IDLE_RANGE, "max_hours": MAX_RANGE}}


@router.get("/org/security")
def get_policy(actor: Admin, db: DB):
    return _policy_out(db.get(Organization, actor.org_id))


@router.put("/org/security")
def put_policy(req: PolicyIn, actor: Owner, request: Request, db: DB):
    org = db.get(Organization, actor.org_id)
    org.session_idle_minutes, org.session_max_hours = req.session_idle_minutes, req.session_max_hours
    audit(db, actor, "org.security_policy",
          f"idle={req.session_idle_minutes or 'none'} min, max={req.session_max_hours or 'none'} h", request=request)
    db.commit()
    return _policy_out(org)


# -------------------------------------------------------------- exports
def _day(value: date | None, end: bool) -> datetime | None:
    if value is None:
        return None
    start = datetime(value.year, value.month, value.day)
    return start + timedelta(days=1) if end else start


@router.get("/org/audit/export")
def export_audit(actor: Admin, request: Request, db: DB, since: date | None = None,
                 until: date | None = None, format: str = Query("csv", pattern="^(csv|jsonl)$")):
    """The audit log between two dates (UTC, both included), oldest first."""
    q = select(AuditEvent).where(AuditEvent.org_id == actor.org_id)
    if since:
        q = q.where(AuditEvent.created_at >= _day(since, False))
    if until:
        q = q.where(AuditEvent.created_at < _day(until, True))
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    if total > EXPORT_MAX_ROWS:
        raise HTTPException(413, f"{total} events: export at most {EXPORT_MAX_ROWS} at a time (narrow the dates)")
    rows = list(db.scalars(q.order_by(AuditEvent.created_at, AuditEvent.id)))
    span = f"{since or 'start'}..{until or 'now'}"
    audit(db, actor, "audit.exported", f"{len(rows)} events, {span}, {format}", request=request)
    db.commit()
    name = f"audit-{actor.org_id}-{since or 'start'}-{until or date.today()}"
    fields = ["id", "created_at", "actor", "action", "target", "ip"]
    values = [[e.id, _time(e.created_at), e.actor, e.action, e.target or "", e.ip or ""] for e in rows]
    if format == "jsonl":
        body = "".join(json.dumps(dict(zip(fields, v))) + "\n" for v in values)
        return Response(body, media_type="application/x-ndjson",
                        headers={"Content-Disposition": f'attachment; filename="{name}.jsonl"'})
    return csv_response(fields, values, f"{name}.csv")


@router.get("/org/access-review.csv")
def access_review(actor: Admin, request: Request, db: DB):
    """Who can reach this organisation's data, for a periodic access review:
    every member, with role and last sign-in, and every API token."""
    now = utcnow()
    sessions = dict(db.execute(select(UserSession.user_id, func.count(UserSession.id))
                               .where(UserSession.org_id == actor.org_id, UserSession.expires_at > now)
                               .group_by(UserSession.user_id)).all())
    rows = []
    for u, m in db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                           .where(Membership.org_id == actor.org_id).order_by(User.email)).all():
        rows.append(["member", u.name, u.email, m.role, "yes" if u.is_active else "no",
                     "single sign-on only" if u.password_hash == "!sso" else "password or single sign-on",
                     _time(m.created_at), _time(u.last_login_at) or "", sessions.get(u.id, 0), ""])
    for t in db.scalars(select(ApiToken).where(ApiToken.org_id == actor.org_id).order_by(ApiToken.created_at)):
        rows.append(["api_token", t.name, "", t.role, "no" if t.revoked_at else "yes", "token",
                     _time(t.created_at), _time(t.last_used_at) or "", "", _time(t.revoked_at) or ""])
    audit(db, actor, "access_review.exported", f"{len(rows)} rows", request=request)
    db.commit()
    return csv_response(["kind", "name", "email", "role", "active", "sign_in", "created_at", "last_used_at",
                         "open_sessions", "revoked_at"], rows, f"access-review-{actor.org_id}-{date.today()}.csv")
