"""Single sign-on with OpenID Connect, one identity provider per organisation.

The flow is the authorization code flow with PKCE:

  1. POST /api/v1/auth/sso/start, with an email address (its domain finds the
     organisation) or an organisation id (its sign-in link). The answer is the
     identity provider's sign-in address; the state, nonce and PKCE verifier go
     in a short-lived encrypted cookie.
  2. The provider sends the browser back to /api/v1/auth/sso/callback with a
     code. The server exchanges it, with the client secret, for an ID token,
     checks the token's signature against the provider's published keys, its
     issuer, audience, expiry and nonce, and that the email's domain is one the
     organisation listed.
  3. The browser gets a session that reaches that organisation only: an
     organisation's provider can sign in any email it likes, so it must never
     open another organisation's data, even for an account that is a member of
     both.

Signatures are checked with `cryptography` (RS*, PS* and ES* algorithms);
"none" and HMAC algorithms are refused. Every call to the provider goes
through netcheck, has a timeout and follows no redirects.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import certifi
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select

from api import crypto, netcheck
from api.auth import DB, Admin, Owner, audit, normalize_email, start_session
from api.db import utcnow
from api.models import Membership, Organization, SsoConfig, User, UserSession
from api.org import public_url

STATE_COOKIE = "vtf_sso"
STATE_SECONDS = 600
TIMEOUT = 10
CACHE_SECONDS = 3600
MAX_ANSWER = 1_000_000
CLOCK_SKEW = 120
JOIN_ROLES = ("viewer", "member")
DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
ALGORITHMS = {
    "RS256": ("RSA", hashes.SHA256), "RS384": ("RSA", hashes.SHA384), "RS512": ("RSA", hashes.SHA512),
    "PS256": ("PSS", hashes.SHA256), "PS384": ("PSS", hashes.SHA384), "PS512": ("PSS", hashes.SHA512),
    "ES256": ("EC", hashes.SHA256), "ES384": ("EC", hashes.SHA384), "ES512": ("EC", hashes.SHA512),
}
CURVES = {"P-256": ec.SECP256R1, "P-384": ec.SECP384R1, "P-521": ec.SECP521R1}


class SsoError(Exception):
    """Something the person or an admin can act on; the message is shown."""


# ---------------------------------------------------------------- HTTP
class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


_opener = urllib.request.build_opener(_NoRedirects, urllib.request.HTTPSHandler(
    context=ssl.create_default_context(cafile=certifi.where())))


def check_url(url: str, what: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" and not (parts.scheme == "http" and netcheck.private_allowed()):
        raise SsoError(f"The {what} must use https://")
    try:
        netcheck.check_endpoint(url)
    except netcheck.EndpointBlocked as exc:
        raise SsoError(str(exc)) from None


def _request(url: str, data: bytes | None = None, headers: dict | None = None) -> dict:
    """GET (or POST `data`) and parse a JSON answer. Tests replace this."""
    req = urllib.request.Request(url, data=data, headers={"Accept": "application/json",
                                                          "User-Agent": "VisualTaskFactory-SSO/1", **(headers or {})})
    host = urllib.parse.urlsplit(url).hostname
    try:
        with _opener.open(req, timeout=TIMEOUT) as r:
            body = r.read(MAX_ANSWER)
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read(5000))
            why = detail.get("error_description") or detail.get("error") or ""
        except (ValueError, AttributeError):
            why = ""
        raise SsoError(f"{host} answered HTTP {e.code}" + (f": {str(why)[:200]}" if why else "")) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SsoError(f"{host} could not be reached: {getattr(e, 'reason', e)}") from None
    try:
        out = json.loads(body)
    except ValueError:
        raise SsoError(f"{host} did not answer with JSON") from None
    if not isinstance(out, dict):
        raise SsoError(f"{host} did not answer with a JSON object")
    return out


def fetch(url: str, what: str, data: dict | None = None, headers: dict | None = None) -> dict:
    check_url(url, what)
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    if body is not None:
        headers = {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}
    return _request(url, body, headers)


_cache: dict[str, tuple[float, Any]] = {}
_cache_lock = threading.Lock()


def _cached(key: str, fresh: bool, load):
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(key)
    if hit and not fresh and now - hit[0] < CACHE_SECONDS:
        return hit[1]
    value = load()
    with _cache_lock:
        _cache[key] = (now, value)
    return value


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def _same_issuer(a: str, b: str) -> bool:
    return a.rstrip("/") == b.rstrip("/")


def discovery(issuer: str, fresh: bool = False) -> dict:
    def load():
        d = fetch(issuer.rstrip("/") + "/.well-known/openid-configuration", "issuer")
        if not _same_issuer(str(d.get("issuer", "")), issuer):
            raise SsoError(f"The provider calls itself {str(d.get('issuer'))[:200]!r}, not {issuer!r}: "
                           "use that as the issuer")
        for k in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not isinstance(d.get(k), str):
                raise SsoError(f"The provider's configuration has no {k}")
        if "code" not in d.get("response_types_supported", ["code"]):
            raise SsoError("The provider does not support the authorization code flow")
        return d

    return _cached("d:" + issuer, fresh, load)


def jwks(uri: str, fresh: bool = False) -> list[dict]:
    def load():
        keys = fetch(uri, "key set address").get("keys")
        if not isinstance(keys, list):
            raise SsoError("The provider's key set has no keys")
        return [k for k in keys if isinstance(k, dict)]

    return _cached("k:" + uri, fresh, load)


# ------------------------------------------------------- ID token checks
def b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _int(s: str) -> int:
    return int.from_bytes(b64d(s), "big")


def public_key(jwk: dict):
    if jwk.get("kty") == "RSA":
        return rsa.RSAPublicNumbers(_int(jwk["e"]), _int(jwk["n"])).public_key()
    if jwk.get("kty") == "EC" and jwk.get("crv") in CURVES:
        return ec.EllipticCurvePublicNumbers(_int(jwk["x"]), _int(jwk["y"]), CURVES[jwk["crv"]]()).public_key()
    raise ValueError("unsupported key")


def _verify(key, family: str, digest, signature: bytes, data: bytes) -> bool:
    try:
        if family == "RSA" and isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, data, padding.PKCS1v15(), digest())
        elif family == "PSS" and isinstance(key, rsa.RSAPublicKey):
            key.verify(signature, data, padding.PSS(mgf=padding.MGF1(digest()), salt_length=digest.digest_size),
                       digest())
        elif family == "EC" and isinstance(key, ec.EllipticCurvePublicKey):
            n = (key.curve.key_size + 7) // 8
            if len(signature) != 2 * n:
                return False
            der = encode_dss_signature(int.from_bytes(signature[:n], "big"), int.from_bytes(signature[n:], "big"))
            key.verify(der, data, ec.ECDSA(digest()))
        else:
            return False
    except InvalidSignature:
        return False
    return True


def verify_id_token(token: str, issuer: str, client_id: str, nonce: str, jwks_uri: str,
                    now: float | None = None) -> dict:
    """The token's claims, if its signature and claims are right."""
    try:
        head_b64, body_b64, sig_b64 = token.split(".")
        header, claims, signature = json.loads(b64d(head_b64)), json.loads(b64d(body_b64)), b64d(sig_b64)
    except ValueError:
        raise SsoError("The ID token is malformed") from None
    if not isinstance(header, dict) or not isinstance(claims, dict):
        raise SsoError("The ID token is malformed")
    alg = header.get("alg")
    if alg not in ALGORITHMS:
        raise SsoError(f"The ID token is signed with {str(alg)[:20]!r}, which is not accepted")
    family, digest = ALGORITHMS[alg]
    kty = "EC" if family == "EC" else "RSA"
    data = f"{head_b64}.{body_b64}".encode()
    kid = header.get("kid")

    def candidates(keys):
        return [k for k in keys if k.get("kty") == kty and k.get("use", "sig") == "sig"
                and (kid is None or k.get("kid") == kid) and k.get("alg", alg) == alg]

    found = candidates(jwks(jwks_uri))
    if not found and kid is not None:
        found = candidates(jwks(jwks_uri, fresh=True))  # the provider may have rotated its keys
    ok = False
    for jwk in found:
        try:
            key = public_key(jwk)
        except (ValueError, KeyError, TypeError):
            continue
        if _verify(key, family, digest, signature, data):
            ok = True
            break
    if not ok:
        raise SsoError("The ID token's signature does not match the provider's keys")

    now = time.time() if now is None else now
    if not _same_issuer(str(claims.get("iss", "")), issuer):
        raise SsoError("The ID token comes from another issuer")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if client_id not in auds or (len(auds) > 1 and claims.get("azp", client_id) != client_id):
        raise SsoError("The ID token is for another application")
    exp = claims.get("exp")
    if not isinstance(exp, (int, float)) or exp < now - CLOCK_SKEW:
        raise SsoError("The ID token has expired: check the server's clock")
    iat = claims.get("iat")
    if isinstance(iat, (int, float)) and iat > now + CLOCK_SKEW:
        raise SsoError("The ID token is dated in the future: check the server's clock")
    if not hmac.compare_digest(str(claims.get("nonce", "")).encode(), nonce.encode()):
        raise SsoError("The ID token does not belong to this sign-in")
    if not isinstance(claims.get("sub"), str):
        raise SsoError("The ID token has no subject")
    return claims


# ------------------------------------------------------------- sign-in
router = APIRouter(prefix="/api/v1/auth/sso")


def callback_url(request: Request) -> str:
    return public_url(request, "/api/v1/auth/sso/callback")


def sign_in_url(request: Request, org_id: int) -> str:
    return public_url(request, f"/console?sso={org_id}")


def _domain(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


class StartIn(BaseModel):
    email: str | None = Field(default=None, max_length=320)
    org_id: int | None = None


def _config_for(db, req: StartIn) -> SsoConfig:
    enabled = select(SsoConfig).where(SsoConfig.enabled.is_(True))
    if req.org_id is not None:
        cfg = db.scalars(enabled.where(SsoConfig.org_id == req.org_id)).first()
        if cfg is None:
            raise HTTPException(404, "This organisation has no single sign-on")
        return cfg
    if not req.email or "@" not in req.email:
        raise HTTPException(422, "Give your work email address")
    domain = _domain(normalize_email(req.email))
    found = [c for c in db.scalars(enabled) if domain in (c.domains or [])]
    if not found:
        raise HTTPException(404, f"No organisation here uses single sign-on for @{domain}")
    if len(found) > 1:
        raise HTTPException(409, "Several organisations use single sign-on for this domain: "
                                 "use your organisation's sign-in link")
    return found[0]


def _pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


@router.post("/start")
def start(req: StartIn, request: Request, response: Response, db: DB):
    cfg = _config_for(db, req)
    try:
        d = discovery(cfg.issuer)
        check_url(d["authorization_endpoint"], "sign-in address")
    except SsoError as exc:
        raise HTTPException(502, f"Single sign-on is not working: {exc}") from None
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier, challenge = _pkce()
    redirect = callback_url(request)
    params = {"response_type": "code", "client_id": cfg.client_id, "redirect_uri": redirect,
              "scope": "openid email profile", "state": state, "nonce": nonce,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    if req.email:
        params["login_hint"] = normalize_email(req.email)
    sep = "&" if "?" in d["authorization_endpoint"] else "?"
    url = d["authorization_endpoint"] + sep + urllib.parse.urlencode(params)
    cookie = crypto.encrypt(json.dumps({"o": cfg.org_id, "s": state, "n": nonce, "v": verifier, "r": redirect,
                                        "e": int(time.time()) + STATE_SECONDS}))
    response.set_cookie(STATE_COOKIE, cookie, max_age=STATE_SECONDS, httponly=True,
                        secure=request.url.scheme == "https", samesite="lax", path="/api/v1/auth/sso")
    return {"url": url}


def _fail(message: str) -> RedirectResponse:
    r = RedirectResponse("/console?" + urllib.parse.urlencode({"sso_error": message[:300]}), status_code=303)
    r.delete_cookie(STATE_COOKIE, path="/api/v1/auth/sso")
    return r


def _token_request(cfg: SsoConfig, d: dict, code: str, redirect: str, verifier: str) -> dict:
    fields = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect, "code_verifier": verifier}
    secret = crypto.decrypt(cfg.client_secret_encrypted)
    headers = {}
    methods = d.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    if "client_secret_basic" in methods:
        pair = f"{urllib.parse.quote(cfg.client_id, safe='')}:{urllib.parse.quote(secret, safe='')}"
        headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
    else:
        fields |= {"client_id": cfg.client_id, "client_secret": secret}
    return fetch(d["token_endpoint"], "token address", data=fields, headers=headers)


def _person(db, cfg: SsoConfig, claims: dict, request: Request) -> User:
    """The account the claims sign in, joined to the organisation if allowed."""
    email = claims.get("email")
    if not isinstance(email, str) or "@" not in email:
        raise SsoError("The identity provider sent no email address: allow the email scope for this application")
    if claims.get("email_verified") in (False, "false"):
        raise SsoError("The identity provider says this email address is not verified")
    email = normalize_email(email)
    if _domain(email) not in (cfg.domains or []):
        raise SsoError(f"@{_domain(email)} is not one of this organisation's single sign-on domains")
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is not None and not user.is_active:
        raise SsoError("This account is switched off")
    member = user is not None and db.scalars(select(Membership).where(
        Membership.user_id == user.id, Membership.org_id == cfg.org_id)).first() is not None
    if member:
        return user
    if not cfg.auto_join:
        raise SsoError("You are not a member of this organisation yet: ask an admin to invite you")
    if user is None:
        name = claims.get("name") if isinstance(claims.get("name"), str) else ""
        user = User(email=email, name=(name.strip() or email.split("@")[0])[:200], password_hash="!sso")
        db.add(user)
        db.flush()
    db.add(Membership(user_id=user.id, org_id=cfg.org_id, role=cfg.default_role))
    audit(db, email, "member.joined_sso", email, org_id=cfg.org_id, request=request)
    return user


@router.get("/callback")
def callback(request: Request, db: DB, code: str = Query("", max_length=4000), state: str = Query("", max_length=200),
             error: str = Query("", max_length=200), error_description: str = Query("", max_length=500)):
    raw = request.cookies.get(STATE_COOKIE)
    try:
        saved = json.loads(crypto.decrypt(raw)) if raw else None
    except (crypto.SecretKeyMissing, ValueError):
        saved = None
    if not saved or saved.get("e", 0) < time.time():
        return _fail("The sign-in took too long or started in another browser: try again")
    if not hmac.compare_digest(state.encode(), str(saved.get("s", "")).encode()):
        return _fail("The sign-in could not be matched to this browser: try again")
    org_id = saved["o"]
    if error:
        audit(db, "sso", "auth.sso_failed", f"provider: {error}", org_id=org_id, request=request)
        db.commit()
        return _fail(f"The identity provider refused the sign-in: {error_description or error}")
    cfg = db.scalars(select(SsoConfig).where(SsoConfig.org_id == org_id, SsoConfig.enabled.is_(True))).first()
    if cfg is None or not code:
        return _fail("Single sign-on is not available for this organisation")
    try:
        d = discovery(cfg.issuer)
        tokens = _token_request(cfg, d, code, saved["r"], saved["v"])
        if not isinstance(tokens.get("id_token"), str):
            raise SsoError("The identity provider sent no ID token")
        claims = verify_id_token(tokens["id_token"], cfg.issuer, cfg.client_id, saved["n"], d["jwks_uri"])
        user = _person(db, cfg, claims, request)
    except (SsoError, crypto.SecretKeyMissing) as exc:
        db.rollback()
        audit(db, "sso", "auth.sso_failed", str(exc), org_id=org_id, request=request)
        db.commit()
        return _fail(str(exc))
    response = RedirectResponse("/console", status_code=303)
    response.delete_cookie(STATE_COOKIE, path="/api/v1/auth/sso")
    start_session(db, response, request, user, cfg.org_id, sso=True)
    audit(db, user.email, "auth.sso_login", f"sub:{claims['sub']}"[:300], org_id=cfg.org_id, request=request)
    db.commit()
    return response


# ------------------------------------------------------------ settings
settings_router = APIRouter(prefix="/api/v1/org/sso")


class SsoIn(BaseModel):
    issuer: str = Field(min_length=8, max_length=500)
    client_id: str = Field(min_length=1, max_length=300)
    client_secret: str | None = Field(default=None, max_length=2000)  # kept when left out on an update
    domains: list[str] = Field(min_length=1, max_length=20)
    auto_join: bool = False
    default_role: str = "viewer"
    required: bool = False
    enabled: bool = True

    @field_validator("domains")
    @classmethod
    def _domains(cls, v: list[str]) -> list[str]:
        out = sorted({d.strip().lower().lstrip("@") for d in v if d.strip()})
        bad = [d for d in out if not DOMAIN.match(d)]
        if bad or not out:
            raise ValueError(f"not an email domain: {', '.join(bad) or '(none)'}")
        return out

    @field_validator("default_role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in JOIN_ROLES:
            raise ValueError("people who join through single sign-on start as viewer or member")
        return v


def _out(request: Request, org_id: int, cfg: SsoConfig | None) -> dict:
    return {"callback_url": callback_url(request), "sign_in_url": sign_in_url(request, org_id),
            "config": None if cfg is None else {
                "issuer": cfg.issuer, "client_id": cfg.client_id, "domains": cfg.domains, "auto_join": cfg.auto_join,
                "default_role": cfg.default_role, "required": cfg.required, "enabled": cfg.enabled,
                "updated_at": cfg.updated_at.isoformat() + "Z"}}


def _config(db, org_id: int) -> SsoConfig | None:
    return db.scalars(select(SsoConfig).where(SsoConfig.org_id == org_id)).first()


@settings_router.get("")
def get_settings(actor: Admin, request: Request, db: DB):
    return _out(request, actor.org_id, _config(db, actor.org_id))


@settings_router.put("")
def put_settings(req: SsoIn, actor: Owner, request: Request, db: DB):
    cfg = _config(db, actor.org_id)
    if cfg is None and not req.client_secret:
        raise HTTPException(422, "The client secret is needed")
    issuer = req.issuer.strip()
    try:
        check_url(issuer, "issuer")
        discovery(issuer, fresh=True)
    except SsoError as exc:
        raise HTTPException(422, f"The issuer could not be used: {exc}") from None
    created = cfg is None
    if created:
        cfg = SsoConfig(org_id=actor.org_id)
        db.add(cfg)
    cfg.issuer, cfg.client_id, cfg.domains = issuer, req.client_id.strip(), req.domains
    cfg.auto_join, cfg.default_role, cfg.required, cfg.enabled = (req.auto_join, req.default_role, req.required,
                                                                  req.enabled)
    if req.client_secret:
        cfg.client_secret_encrypted = crypto.encrypt(req.client_secret)
    cfg.updated_at = utcnow()
    audit(db, actor, "sso.created" if created else "sso.updated",
          f"{issuer} domains={','.join(req.domains)} required={req.required} enabled={req.enabled}", request=request)
    db.commit()
    return _out(request, actor.org_id, cfg)


@settings_router.delete("", status_code=204)
def delete_settings(actor: Owner, request: Request, db: DB):
    cfg = _config(db, actor.org_id)
    if cfg is None:
        raise HTTPException(404, "This organisation has no single sign-on")
    db.delete(cfg)
    db.execute(delete(UserSession).where(UserSession.sso_org_id == actor.org_id))
    audit(db, actor, "sso.removed", cfg.issuer, request=request)
    db.commit()
    return Response(status_code=204)


@settings_router.post("/test")
def test_settings(actor: Admin, db: DB):
    """Fetch the provider's configuration and keys now."""
    cfg = _config(db, actor.org_id)
    if cfg is None:
        raise HTTPException(404, "This organisation has no single sign-on")
    try:
        d = discovery(cfg.issuer, fresh=True)
        keys = jwks(d["jwks_uri"], fresh=True)
    except SsoError as exc:
        return {"ok": False, "error": str(exc)}
    org = db.get(Organization, actor.org_id)
    return {"ok": True, "organisation": org.name, "authorization_endpoint": d["authorization_endpoint"],
            "keys": len(keys)}
