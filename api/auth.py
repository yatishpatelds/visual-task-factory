"""Accounts: who is making a request, in which organisation, with which role.

A request is authenticated one of three ways:
  - a session cookie (the console): set at sign-in, httpOnly, 14 days. Requests
    that change something must also send the header X-VTF-CSRF: 1, which a
    page on another site cannot add without a CORS preflight this API refuses;
  - an API token (scripts, CI): `Authorization: Bearer vtf_...`, one
    organisation, a fixed role;
  - the admin token (VTF_ADMIN_TOKEN): owner of the first organisation. For
    setting up the first account and for emergencies.

A browser signs in with a password, or through an organisation's single
sign-on (api/sso.py). A single sign-on session reaches that organisation only,
so one organisation's identity provider can never open another's data. An
organisation can require single sign-on: password sessions then cannot enter
it, except an owner's, so a broken identity provider cannot lock everyone out.

Passwords are hashed with scrypt; session, invitation and API tokens are
random and only their SHA-256 is stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from api import limits
from api.db import get_db, utcnow
from api.models import ROLES, ApiToken, AuditEvent, Invitation, Membership, Organization, SsoConfig, User, UserSession

COOKIE = "vtf_session"
SESSION_DAYS = 14
INVITE_DAYS = 7
RESET_HOURS = 24
MIN_PASSWORD = 10
CSRF_HEADER = "x-vtf-csrf"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

DB = Annotated[Session, Depends(get_db)]


# ------------------------------------------------------------------ secrets
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    n, r, p = 2**14, 8, 1
    digest = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    b64 = base64.b64encode
    return f"scrypt${n}${r}${p}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, base64.b64decode(digest))


_DUMMY_HASH = hash_password(secrets.token_hex(8))  # so an unknown email takes as long as a wrong password


def new_token(prefix: str = "") -> tuple[str, str]:
    """(token, its hash): the token is shown once, the hash stored."""
    token = prefix + secrets.token_urlsafe(32)
    return token, token_hash(token)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()


# ------------------------------------------------------------------- actor
@dataclass
class Actor:
    org_id: int
    role: str
    user_id: int | None = None
    label: str = ""  # for the audit log
    via: str = "session"  # session | token | admin
    session_id: int | None = None

    def can(self, role: str) -> bool:
        return ROLES.index(self.role) >= ROLES.index(role)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def audit(db: Session, actor: Actor | str, action: str, target: str | None = None, org_id: int | None = None,
          request: Request | None = None) -> None:
    db.add(AuditEvent(org_id=org_id if org_id is not None else getattr(actor, "org_id", None),
                      actor=actor if isinstance(actor, str) else actor.label, action=action,
                      target=target[:300] if target else None, ip=client_ip(request) if request else None))


def first_org(db: Session) -> Organization:
    org = db.scalars(select(Organization).order_by(Organization.id).limit(1)).first()
    if org is None:
        org = Organization(name="Default")
        db.add(org)
        db.commit()
    return org


def sso_required(db: Session, org_id: int) -> bool:
    return db.scalars(select(SsoConfig.id).where(SsoConfig.org_id == org_id, SsoConfig.enabled.is_(True),
                                                 SsoConfig.required.is_(True))).first() is not None


def password_may_enter(db: Session, membership: Membership) -> bool:
    """Whether a password session may use this membership."""
    return membership.role == "owner" or not sso_required(db, membership.org_id)


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header[:7].lower() == "bearer " else ""


def current_actor(request: Request, db: DB) -> Actor:
    actor = _resolve_actor(request, db)
    if actor.via != "admin":
        limits.check_api_call(actor.org_id)
    return actor


def _resolve_actor(request: Request, db: DB) -> Actor:
    bearer = _bearer(request)
    if bearer:
        admin = os.environ.get("VTF_ADMIN_TOKEN", "")
        if admin and hmac.compare_digest(bearer.encode(), admin.encode()):
            return Actor(org_id=first_org(db).id, role="owner", label="admin-token", via="admin")
        if bearer.startswith("vtf_"):
            tok = db.scalars(select(ApiToken).where(ApiToken.token_hash == token_hash(bearer))).first()
            if tok and tok.revoked_at is None:
                now = utcnow()
                if tok.last_used_at is None or now - tok.last_used_at > timedelta(minutes=5):
                    tok.last_used_at = now
                    db.commit()
                return Actor(org_id=tok.org_id, role=tok.role, label=f"token:{tok.name}", via="token")
        raise HTTPException(401, "Missing or wrong token")

    cookie = request.cookies.get(COOKIE)
    if cookie:
        found = db.execute(select(UserSession, User).join(User, User.id == UserSession.user_id)
                           .where(UserSession.token_hash == token_hash(cookie))).first()
        if found:
            sess, user = found
            now = utcnow()
            membership = db.scalars(select(Membership).where(Membership.user_id == user.id,
                                                             Membership.org_id == sess.org_id)).first()
            if sess.sso_org_id is not None:
                if sess.org_id != sess.sso_org_id or not _sso_enabled(db, sess.sso_org_id):
                    membership = None
            elif membership and not password_may_enter(db, membership):
                membership = None
            if sess.expires_at > now and user.is_active and membership:
                ended = _policy_ends(db.get(Organization, sess.org_id), sess, now)
                if ended:
                    db.delete(sess)
                    db.commit()
                    raise HTTPException(401, ended)
                if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
                    raise HTTPException(403, "Missing the X-VTF-CSRF header")
                if now - sess.last_seen_at > timedelta(minutes=5):
                    sess.last_seen_at = now
                    db.commit()
                return Actor(org_id=sess.org_id, role=membership.role, user_id=user.id, label=user.email,
                             session_id=sess.id)
            if membership is None and sess.expires_at > now and user.is_active and sess.sso_org_id is None:
                # Removed from the session's organisation: fall back to another one.
                other = next((m for m in db.scalars(select(Membership).where(Membership.user_id == user.id)
                                                    .order_by(Membership.id)) if password_may_enter(db, m)), None)
                if other:
                    sess.org_id = other.org_id
                    db.commit()
                    return _resolve_actor(request, db)
    raise HTTPException(401, "Not signed in")


def _policy_ends(org: Organization, sess: UserSession, now) -> str | None:
    """Why the organisation's security policy ends this session, if it does."""
    if org.session_idle_minutes and now - sess.last_seen_at > timedelta(minutes=org.session_idle_minutes):
        return f"Signed out after {org.session_idle_minutes} minutes without activity: sign in again"
    if org.session_max_hours and now - sess.created_at > timedelta(hours=org.session_max_hours):
        return f"Signed out: sessions in this organisation last {org.session_max_hours} hours. Sign in again"
    return None


def _sso_enabled(db: Session, org_id: int) -> bool:
    return db.scalars(select(SsoConfig.id).where(SsoConfig.org_id == org_id,
                                                 SsoConfig.enabled.is_(True))).first() is not None


def need(role: str):
    """A dependency: the actor, if their role is at least `role`."""

    def check(actor: Annotated[Actor, Depends(current_actor)]) -> Actor:
        if not actor.can(role):
            raise HTTPException(403, f"This needs the {role} role or higher")
        return actor

    return check


Viewer = Annotated[Actor, Depends(need("viewer"))]
Member = Annotated[Actor, Depends(need("member"))]
Admin = Annotated[Actor, Depends(need("admin"))]
Owner = Annotated[Actor, Depends(need("owner"))]


# ------------------------------------------------------------ sign-in limit
class FailureLimit:
    """At most `limit` failed sign-ins per key in `window` seconds."""

    def __init__(self, limit: int = 10, window: float = 900.0):
        self.limit, self.window, self.lock = limit, window, threading.Lock()
        self.fails: dict[str, deque] = defaultdict(deque)

    def blocked(self, *keys: str) -> bool:
        now = time.monotonic()
        with self.lock:
            for k in keys:
                q = self.fails[k]
                while q and now - q[0] > self.window:
                    q.popleft()
                if len(q) >= self.limit:
                    return True
        return False

    def fail(self, *keys: str) -> None:
        with self.lock:
            for k in keys:
                self.fails[k].append(time.monotonic())

    def clear(self) -> None:
        with self.lock:
            self.fails.clear()


login_failures = FailureLimit()


# ------------------------------------------------------------------ routes
router = APIRouter(prefix="/api/v1/auth")


class Password(BaseModel):
    password: str = Field(max_length=200)

    @field_validator("password")
    @classmethod
    def _long_enough(cls, v: str) -> str:
        if len(v) < MIN_PASSWORD:
            raise ValueError(f"must be at least {MIN_PASSWORD} characters")
        return v


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class SetupIn(Password):
    setup_token: str
    email: str = Field(min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+$")
    name: str = Field(min_length=1, max_length=200)
    org_name: str = Field(min_length=1, max_length=200)


def start_session(db: Session, response: Response, request: Request, user: User, org_id: int,
                  sso: bool = False) -> None:
    token, digest = new_token()
    now = utcnow()
    for old in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at < now)):
        db.delete(old)
    db.add(UserSession(token_hash=digest, user_id=user.id, org_id=org_id, expires_at=now + timedelta(days=SESSION_DAYS),
                       ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:300],
                       sso_org_id=org_id if sso else None))
    user.last_login_at = now
    secure = request.url.scheme == "https"
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, secure=secure, samesite="lax",
                        path="/")


def user_out(db: Session, user: User, actor: Actor | None = None) -> dict:
    """The account and the organisations this browser can switch to."""
    q = (select(Organization, Membership).join(Membership, Membership.org_id == Organization.id)
         .where(Membership.user_id == user.id).order_by(Organization.name))
    sess = db.get(UserSession, actor.session_id) if actor and actor.session_id else None
    if sess and sess.sso_org_id is not None:
        q = q.where(Organization.id == sess.sso_org_id)
    rows = [(o, m) for o, m in db.execute(q).all() if (sess and sess.sso_org_id is not None)
            or password_may_enter(db, m)]
    return {"id": user.id, "email": user.email, "name": user.name, "sso": bool(sess and sess.sso_org_id is not None),
            "orgs": [{"id": o.id, "name": o.name, "role": m.role} for o, m in rows]}


@router.get("/status")
def status(db: DB):
    """Public: whether the first account still has to be created."""
    has_users = db.scalars(select(User.id).limit(1)).first() is not None
    return {"needs_setup": not has_users, "setup_possible": bool(os.environ.get("VTF_ADMIN_TOKEN"))}


@router.post("/setup", status_code=201)
def setup(req: SetupIn, request: Request, response: Response, db: DB):
    """Create the first account, owner of the first organisation. Needs the
    admin token, and only works while there are no accounts."""
    admin = os.environ.get("VTF_ADMIN_TOKEN", "")
    if not admin or not hmac.compare_digest(req.setup_token.encode(), admin.encode()):
        raise HTTPException(401, "Wrong setup token")
    if db.scalars(select(User.id).limit(1)).first() is not None:
        raise HTTPException(409, "Setup is done: sign in instead")
    org = first_org(db)
    org.name = req.org_name.strip()
    user = User(email=normalize_email(req.email), name=req.name.strip(), password_hash=hash_password(req.password))
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, org_id=org.id, role="owner"))
    audit(db, user.email, "account.setup", user.email, org_id=org.id, request=request)
    start_session(db, response, request, user, org.id)
    db.commit()
    return user_out(db, user)


@router.post("/login")
def login(req: Credentials, request: Request, response: Response, db: DB):
    email, ip = normalize_email(req.email), client_ip(request)
    if login_failures.blocked(f"ip:{ip}", f"email:{email}"):
        raise HTTPException(429, "Too many failed sign-ins: try again in 15 minutes")
    user = db.scalars(select(User).where(User.email == email)).first()
    ok = verify_password(req.password, user.password_hash if user else _DUMMY_HASH) and user is not None
    if not ok or not user.is_active:
        login_failures.fail(f"ip:{ip}", f"email:{email}")
        audit(db, email, "auth.login_failed", request=request)
        db.commit()
        raise HTTPException(401, "Wrong email or password")
    memberships = list(db.scalars(select(Membership).where(Membership.user_id == user.id).order_by(Membership.id)))
    if not memberships:
        raise HTTPException(403, "This account belongs to no organisation")
    membership = next((m for m in memberships if password_may_enter(db, m)), None)
    if membership is None:
        audit(db, email, "auth.login_needs_sso", org_id=memberships[0].org_id, request=request)
        db.commit()
        raise HTTPException(403, "Your organisation requires single sign-on: choose \"Sign in with single sign-on\"")
    start_session(db, response, request, user, membership.org_id)
    audit(db, user.email, "auth.login", org_id=membership.org_id, request=request)
    db.commit()
    return user_out(db, user)


@router.post("/logout", status_code=204)
def logout(request: Request, db: DB):
    cookie = request.cookies.get(COOKIE)
    if cookie:
        sess = db.scalars(select(UserSession).where(UserSession.token_hash == token_hash(cookie))).first()
        if sess:
            db.delete(sess)
            db.commit()
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/")
    return response


class SwitchIn(BaseModel):
    org_id: int


@router.post("/switch-org")
def switch_org(req: SwitchIn, actor: Viewer, db: DB):
    if actor.session_id is None:
        raise HTTPException(400, "Only a signed-in browser can switch organisation")
    sess = db.get(UserSession, actor.session_id)
    if sess.sso_org_id is not None and req.org_id != sess.sso_org_id:
        raise HTTPException(403, "This browser signed in through single sign-on, which covers one organisation: "
                                 "sign out and sign in again for another")
    m = db.scalars(select(Membership).where(Membership.user_id == actor.user_id,
                                            Membership.org_id == req.org_id)).first()
    if not m:
        raise HTTPException(404, "No such organisation")
    if sess.sso_org_id is None and not password_may_enter(db, m):
        raise HTTPException(403, "This organisation requires single sign-on: sign out and sign in with it")
    db.get(UserSession, actor.session_id).org_id = req.org_id
    db.commit()
    return {"org_id": req.org_id}


class PasswordChange(Password):
    current_password: str = Field(min_length=1, max_length=200)


@router.post("/password", status_code=204)
def change_password(req: PasswordChange, actor: Viewer, request: Request, db: DB):
    if actor.user_id is None:
        raise HTTPException(400, "Tokens have no password")
    user = db.get(User, actor.user_id)
    if not verify_password(req.current_password, user.password_hash):
        raise HTTPException(403, "The current password is wrong")
    user.password_hash = hash_password(req.password)
    # Sign out every other browser.
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.id != actor.session_id)):
        db.delete(s)
    audit(db, actor, "account.password_changed", request=request)
    db.commit()
    return Response(status_code=204)


# ------------------------------------------------- invitation and reset links
def _link(db: Session, token: str) -> Invitation:
    inv = db.scalars(select(Invitation).where(Invitation.token_hash == token_hash(token))).first()
    if inv is None or inv.revoked or inv.used_at is not None or inv.expires_at < utcnow():
        raise HTTPException(404, "This link is not valid: it may have expired or been used")
    return inv


@router.get("/links/{token}")
def link_info(token: str, db: DB):
    """Public: what an invitation or reset link is for, before it is used."""
    inv = _link(db, token)
    org = db.get(Organization, inv.org_id)
    has_account = db.scalars(select(User.id).where(User.email == inv.email)).first() is not None
    return {"kind": inv.kind, "email": inv.email, "org": org.name, "role": inv.role, "has_account": has_account}


class AcceptIn(BaseModel):
    token: str
    password: str = Field(min_length=1, max_length=200)
    name: str = Field(default="", max_length=200)


@router.post("/links/accept")
def accept(req: AcceptIn, request: Request, response: Response, db: DB):
    """Use an invitation (new account, or an existing one with its password)
    or a reset link (new password)."""
    inv = _link(db, req.token)
    user = db.scalars(select(User).where(User.email == inv.email)).first()
    if inv.kind == "reset" or user is None:
        Password(password=req.password)  # raises a 422 when too short
    if inv.kind == "reset":
        if user is None:
            raise HTTPException(404, "The account no longer exists")
        user.password_hash = hash_password(req.password)
        for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id)):
            db.delete(s)
        action = "account.password_reset"
    elif user is None:
        if not req.name.strip():
            raise HTTPException(422, "Your name is needed")
        user = User(email=inv.email, name=req.name.strip(), password_hash=hash_password(req.password))
        db.add(user)
        db.flush()
        action = "member.joined"
    else:
        if not verify_password(req.password, user.password_hash):
            raise HTTPException(403, "Wrong password for this account")
        action = "member.joined"
    if inv.kind == "invite" and not db.scalars(select(Membership).where(Membership.user_id == user.id,
                                                                        Membership.org_id == inv.org_id)).first():
        db.add(Membership(user_id=user.id, org_id=inv.org_id, role=inv.role))
    inv.used_at = utcnow()
    db.flush()
    audit(db, user.email, action, user.email, org_id=inv.org_id, request=request)
    m = db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.org_id == inv.org_id)).first()
    if m and not password_may_enter(db, m):
        db.commit()  # the account is ready; this organisation is entered through its single sign-on
        return {**user_out(db, user), "sso_required": True, "sso_org_id": inv.org_id}
    start_session(db, response, request, user, inv.org_id)
    db.commit()
    return user_out(db, user)
