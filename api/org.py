"""Organisation management under /api/v1: the current account, members and
their roles, invitation and reset links, API tokens, and the audit log.

Roles: viewer (read), member (+ build task sets, start and manage runs, test
connections), admin (+ connections, members, links, API tokens, audit log),
owner (+ make or remove admins and owners, rename the organisation).

Links are returned once. When SMTP is configured (api/mailer.py) they are also
emailed to the person; without it, the admin copies and sends them.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from api import mailer
from api.auth import (
    DB,
    INVITE_DAYS,
    RESET_HOURS,
    Actor,
    Admin,
    Owner,
    Viewer,
    audit,
    new_token,
    normalize_email,
    user_out,
)
from api.db import utcnow
from api.models import ROLES, ApiToken, AuditEvent, Invitation, Membership, Organization, User, UserSession
from vtf.grading import GRADER_VERSION
from vtf.task import GENERATOR_VERSION

router = APIRouter(prefix="/api/v1")

RolePattern = "^(viewer|member|admin|owner)$"


def _time(t):
    return t.isoformat() + "Z" if t else None


@router.get("/me")
def me(actor: Viewer, db: DB):
    org = db.get(Organization, actor.org_id)
    user = db.get(User, actor.user_id) if actor.user_id else None
    return {"org": {"id": org.id, "name": org.name}, "role": actor.role, "via": actor.via,
            "mail_enabled": mailer.enabled(),
            "user": user_out(db, user, actor) if user else None, "generator": GENERATOR_VERSION, "grader": GRADER_VERSION}


class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@router.patch("/org")
def rename_org(req: OrgIn, actor: Owner, request: Request, db: DB):
    org = db.get(Organization, actor.org_id)
    org.name = req.name.strip()
    audit(db, actor, "org.renamed", org.name, request=request)
    db.commit()
    return {"id": org.id, "name": org.name}


class DeleteOrgIn(BaseModel):
    confirm: str = Field(max_length=200)


@router.delete("/org")
def delete_org(req: DeleteOrgIn, actor: Owner, request: Request, db: DB):
    """Delete the organisation and everything it owns: runs and replies, task
    sets, connections and their keys, tokens, links, the audit log, and the
    accounts of people in no other organisation. It cannot be undone."""
    from api import ops
    from api.models import Run, TaskSet

    if actor.user_id is None:
        raise HTTPException(403, "Sign in as an owner to delete an organisation")
    org = db.get(Organization, actor.org_id)
    if req.confirm.strip() != org.name:
        raise HTTPException(422, "Type the organisation's name exactly to confirm")
    busy = db.scalar(select(func.count(Run.id)).where(Run.org_id == org.id, Run.status.in_(("queued", "running"))))
    building = db.scalar(select(func.count(TaskSet.id)).where(TaskSet.org_id == org.id, TaskSet.status == "building"))
    if busy or building:
        raise HTTPException(409, "Cancel the runs in progress and wait for task sets to finish building first")
    who = actor.label
    counts = ops.purge_org(db, org.id)
    # Kept outside the organisation, so the deletion itself stays on record.
    audit(db, who, "org.deleted", f"{org.name} (#{org.id}): " + ", ".join(f"{v} {k}" for k, v in counts.items()),
          org_id=None, request=request)
    db.commit()
    signed_in = db.scalar(select(func.count(UserSession.id)).where(UserSession.id == actor.session_id)) if actor.session_id else 0
    return {"deleted": org.name, **counts, "signed_out": not signed_in}


@router.post("/orgs", status_code=201)
def create_org(req: OrgIn, actor: Viewer, request: Request, db: DB):
    """A signed-in person creates another organisation and becomes its owner."""
    if actor.user_id is None:
        raise HTTPException(400, "Only a signed-in person can create an organisation")
    org = Organization(name=req.name.strip())
    db.add(org)
    db.flush()
    db.add(Membership(user_id=actor.user_id, org_id=org.id, role="owner"))
    audit(db, actor, "org.created", org.name, org_id=org.id, request=request)
    db.commit()
    return {"id": org.id, "name": org.name}


# ------------------------------------------------------------------ members
def _owners(db, org_id: int) -> int:
    return db.scalar(select(func.count()).select_from(Membership)
                     .where(Membership.org_id == org_id, Membership.role == "owner"))


def _check_role_change(actor: Actor, old: str | None, new: str | None) -> None:
    """Admins manage viewers and members; only owners touch admins and owners."""
    for role in (old, new):
        if role in ("admin", "owner") and not actor.can("owner"):
            raise HTTPException(403, "Only an owner can make or change admins and owners")


@router.get("/org/members")
def members(actor: Viewer, db: DB):
    rows = db.execute(select(User, Membership).join(Membership, Membership.user_id == User.id)
                      .where(Membership.org_id == actor.org_id).order_by(User.name)).all()
    return [{"user_id": u.id, "email": u.email, "name": u.name, "role": m.role, "joined_at": _time(m.created_at),
             "last_login_at": _time(u.last_login_at), "is_you": u.id == actor.user_id} for u, m in rows]


class RoleIn(BaseModel):
    role: str = Field(pattern=RolePattern)


def _membership(db, actor: Actor, user_id: int) -> Membership:
    m = db.scalars(select(Membership).where(Membership.org_id == actor.org_id, Membership.user_id == user_id)).first()
    if m is None:
        raise HTTPException(404, "No such member")
    return m


@router.patch("/org/members/{user_id}")
def set_role(user_id: int, req: RoleIn, actor: Admin, request: Request, db: DB):
    m = _membership(db, actor, user_id)
    _check_role_change(actor, m.role, req.role)
    if m.role == "owner" and req.role != "owner" and _owners(db, actor.org_id) == 1:
        raise HTTPException(409, "An organisation needs at least one owner")
    old, m.role = m.role, req.role
    audit(db, actor, "member.role_changed", f"{db.get(User, user_id).email}: {old} → {req.role}", request=request)
    db.commit()
    return {"user_id": user_id, "role": m.role}


@router.delete("/org/members/{user_id}", status_code=204)
def remove_member(user_id: int, actor: Admin, request: Request, db: DB):
    m = _membership(db, actor, user_id)
    _check_role_change(actor, m.role, None)
    if m.role == "owner" and _owners(db, actor.org_id) == 1:
        raise HTTPException(409, "An organisation needs at least one owner")
    db.delete(m)
    # End their sessions in this organisation.
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user_id, UserSession.org_id == actor.org_id)):
        db.delete(s)
    audit(db, actor, "member.removed", db.get(User, user_id).email, request=request)
    db.commit()
    return Response(status_code=204)


# -------------------------------------------------------------------- links
class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    role: str = Field(default="member", pattern=RolePattern)
    send_email: bool = True


class ResetIn(BaseModel):
    send_email: bool = True


def public_url(request: Request, path: str) -> str:
    base = (mailer._setting("PUBLIC_URL") or str(request.base_url)).rstrip("/")
    return base + path


def _actor_name(db, actor: Actor) -> str:
    user = db.get(User, actor.user_id) if actor.user_id else None
    return f"{user.name} ({user.email})" if user else "An admin"


def _mail(out: dict, send) -> dict:
    """Try to email a link; report the outcome next to the link."""
    out["emailed"], out["email_error"] = False, None
    if not mailer.enabled():
        return out
    try:
        send()
        out["emailed"] = True
    except mailer.MailError as exc:
        out["email_error"] = str(exc)
    return out


def _link_out(inv: Invitation, token: str | None = None) -> dict:
    out = {"id": inv.id, "kind": inv.kind, "email": inv.email, "role": inv.role, "created_at": _time(inv.created_at),
           "expires_at": _time(inv.expires_at)}
    if token:
        out["url"] = f"/console/accept?token={token}"  # shown once
    return out


@router.get("/org/invitations")
def invitations(actor: Admin, db: DB):
    rows = db.scalars(select(Invitation).where(Invitation.org_id == actor.org_id, Invitation.kind == "invite",
                                               Invitation.used_at.is_(None), Invitation.revoked.is_(False),
                                               Invitation.expires_at > utcnow()).order_by(Invitation.id.desc()))
    return [_link_out(i) for i in rows]


@router.post("/org/invitations", status_code=201)
def invite(req: InviteIn, actor: Admin, request: Request, db: DB):
    _check_role_change(actor, None, req.role)
    email = normalize_email(req.email)
    already = db.execute(select(Membership).join(User, User.id == Membership.user_id)
                         .where(User.email == email, Membership.org_id == actor.org_id)).first()
    if already:
        raise HTTPException(409, "This person is already a member")
    token, digest = new_token()
    inv = Invitation(kind="invite", org_id=actor.org_id, email=email, role=req.role, token_hash=digest,
                     created_by=actor.user_id, expires_at=utcnow() + timedelta(days=INVITE_DAYS))
    db.add(inv)
    audit(db, actor, "member.invited", f"{email} as {req.role}", request=request)
    db.commit()
    out = _link_out(inv, token)
    if not req.send_email:
        return out | {"emailed": False, "email_error": None}
    org = db.get(Organization, actor.org_id)
    out = _mail(out, lambda: mailer.invitation(email, org.name, req.role, _actor_name(db, actor),
                                              public_url(request, out["url"]), INVITE_DAYS))
    if out["emailed"]:
        audit(db, actor, "member.invitation_emailed", email, request=request)
        db.commit()
    return out


@router.delete("/org/invitations/{inv_id}", status_code=204)
def revoke_invitation(inv_id: int, actor: Admin, request: Request, db: DB):
    inv = db.get(Invitation, inv_id)
    if inv is None or inv.org_id != actor.org_id:
        raise HTTPException(404, "No such invitation")
    inv.revoked = True
    audit(db, actor, "member.invitation_revoked", inv.email, request=request)
    db.commit()
    return Response(status_code=204)


@router.post("/org/members/{user_id}/reset-link", status_code=201)
def reset_link(user_id: int, actor: Admin, request: Request, db: DB, req: ResetIn | None = None):
    """A link for a member who forgot their password; valid for 24 hours."""
    m = _membership(db, actor, user_id)
    _check_role_change(actor, m.role, None)
    user = db.get(User, user_id)
    token, digest = new_token()
    inv = Invitation(kind="reset", org_id=actor.org_id, email=user.email, role=m.role, token_hash=digest,
                     created_by=actor.user_id, expires_at=utcnow() + timedelta(hours=RESET_HOURS))
    db.add(inv)
    audit(db, actor, "member.reset_link_created", user.email, request=request)
    db.commit()
    out = _link_out(inv, token)
    if req is not None and not req.send_email:
        return out | {"emailed": False, "email_error": None}
    org = db.get(Organization, actor.org_id)
    out = _mail(out, lambda: mailer.password_reset(user.email, org.name, public_url(request, out["url"]), RESET_HOURS))
    if out["emailed"]:
        audit(db, actor, "member.reset_link_emailed", user.email, request=request)
        db.commit()
    return out


@router.post("/org/test-email")
def test_email(actor: Admin, request: Request, db: DB):
    """Send a test message to the signed-in admin's own address."""
    if actor.user_id is None:
        raise HTTPException(400, "Sign in as a person to send a test email to yourself")
    if not mailer.enabled():
        raise HTTPException(503, "Email is not configured on this server")
    to = db.get(User, actor.user_id).email
    try:
        mailer.test_message(to)
    except mailer.MailError as exc:
        raise HTTPException(502, str(exc)) from exc
    audit(db, actor, "mail.test_sent", to, request=request)
    db.commit()
    return {"sent_to": to}


# --------------------------------------------------------------- API tokens
class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    role: str = Field(default="member", pattern=RolePattern)


def _token_out(t: ApiToken, token: str | None = None) -> dict:
    out = {"id": t.id, "name": t.name, "prefix": t.prefix, "role": t.role, "created_at": _time(t.created_at),
           "last_used_at": _time(t.last_used_at)}
    if token:
        out["token"] = token  # shown once
    return out


@router.get("/org/api-tokens")
def api_tokens(actor: Admin, db: DB):
    rows = db.scalars(select(ApiToken).where(ApiToken.org_id == actor.org_id, ApiToken.revoked_at.is_(None))
                      .order_by(ApiToken.id.desc()))
    return [_token_out(t) for t in rows]


@router.post("/org/api-tokens", status_code=201)
def create_api_token(req: TokenIn, actor: Admin, request: Request, db: DB):
    _check_role_change(actor, None, req.role)
    token, digest = new_token("vtf_")
    t = ApiToken(org_id=actor.org_id, name=req.name.strip(), prefix=token[:8], token_hash=digest, role=req.role,
                 created_by=actor.user_id)
    db.add(t)
    audit(db, actor, "api_token.created", f"{t.name} ({req.role})", request=request)
    db.commit()
    return _token_out(t, token)


@router.delete("/org/api-tokens/{token_id}", status_code=204)
def revoke_api_token(token_id: int, actor: Admin, request: Request, db: DB):
    t = db.get(ApiToken, token_id)
    if t is None or t.org_id != actor.org_id:
        raise HTTPException(404, "No such token")
    _check_role_change(actor, t.role, None)
    t.revoked_at = utcnow()
    audit(db, actor, "api_token.revoked", t.name, request=request)
    db.commit()
    return Response(status_code=204)


# -------------------------------------------------------------------- audit
@router.get("/org/audit")
def audit_log(actor: Admin, db: DB, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200)):
    q = select(AuditEvent).where(AuditEvent.org_id == actor.org_id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(q.order_by(AuditEvent.id.desc()).offset(offset).limit(limit))
    return {"total": total, "offset": offset,
            "items": [{"id": e.id, "actor": e.actor, "action": e.action, "target": e.target, "ip": e.ip,
                       "created_at": _time(e.created_at)} for e in rows]}


assert ROLES == ("viewer", "member", "admin", "owner")  # RolePattern lists the same roles
