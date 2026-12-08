"""Single sign-on: the OpenID Connect flow against a fake identity provider,
ID token checks, joining, sessions limited to one organisation, required
single sign-on, and the settings API."""

import base64
import json
import time
import urllib.parse

import pytest

pytest.importorskip("sqlalchemy")
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from test_accounts import ADMIN, CSRF, PASSWORD, app, browser, invite_and_join, setup_owner  # noqa: F401

from api import netcheck, sso

ISSUER = "https://idp.example.net"
CLIENT = "vtf-client"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def num(n: int) -> str:
    return b64(n.to_bytes((n.bit_length() + 7) // 8, "big"))


class IdP:
    """An identity provider: discovery, keys, and a token endpoint that hands
    out an ID token for the code "good-code"."""

    def __init__(self, issuer=ISSUER, alg="RS256"):
        self.issuer, self.alg, self.kid = issuer, alg, "k1"
        if alg.startswith("ES"):
            self.key = ec.generate_private_key(ec.SECP256R1())
            pub = self.key.public_key().public_numbers()
            self.jwk = {"kty": "EC", "crv": "P-256", "x": num(pub.x), "y": num(pub.y)}
        else:
            self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pub = self.key.public_key().public_numbers()
            self.jwk = {"kty": "RSA", "n": num(pub.n), "e": num(pub.e)}
        self.jwk |= {"kid": self.kid, "use": "sig"}
        self.claims: dict = {}
        self.nonce = ""
        self.token_calls: list = []
        self.discovery_issuer = issuer

    def sign(self, claims: dict, alg=None, kid=None, key=None) -> str:
        alg = alg or self.alg
        head = b64(json.dumps({"alg": alg, "typ": "JWT", "kid": kid or self.kid}).encode())
        body = b64(json.dumps(claims).encode())
        data = f"{head}.{body}".encode()
        key = key or self.key
        if alg == "RS256":
            sig = key.sign(data, padding.PKCS1v15(), hashes.SHA256())
        elif alg == "PS256":
            sig = key.sign(data, padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=32), hashes.SHA256())
        elif alg == "ES256":
            r, s = decode_dss_signature(key.sign(data, ec.ECDSA(hashes.SHA256())))
            sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        else:
            sig = b""
        return f"{head}.{body}.{b64(sig)}"

    def id_token(self, **over) -> str:
        now = int(time.time())
        claims = {"iss": self.issuer, "aud": CLIENT, "sub": "user-123", "iat": now, "exp": now + 300,
                  "nonce": self.nonce, "email_verified": True, **self.claims, **over}
        return self.sign({k: v for k, v in claims.items() if v is not None})

    def handle(self, url, data=None, headers=None):
        if url == self.issuer + "/.well-known/openid-configuration":
            return {"issuer": self.discovery_issuer, "authorization_endpoint": self.issuer + "/authorize",
                    "token_endpoint": self.issuer + "/token", "jwks_uri": self.issuer + "/jwks",
                    "response_types_supported": ["code"]}
        if url == self.issuer + "/jwks":
            return {"keys": [self.jwk]}
        if url == self.issuer + "/token":
            form = dict(urllib.parse.parse_qsl(data.decode()))
            self.token_calls.append((form, headers))
            if form.get("code") != "good-code":
                raise sso.SsoError(f"{urllib.parse.urlsplit(url).hostname} answered HTTP 400: invalid_grant")
            return {"id_token": self.id_token(), "access_token": "at"}
        raise sso.SsoError(f"unexpected call to {url}")


@pytest.fixture
def idp(monkeypatch, app):  # noqa: F811
    provider = IdP()
    providers = {ISSUER: provider}
    monkeypatch.setattr(netcheck, "_resolve", lambda host: ["93.184.216.34"])

    def request(url, data=None, headers=None):
        for issuer, p in providers.items():
            if url.startswith(issuer):
                return p.handle(url, data, headers)
        raise sso.SsoError(f"unexpected call to {url}")

    monkeypatch.setattr(sso, "_request", request)
    sso.clear_cache()
    provider.providers = providers
    yield provider
    sso.clear_cache()


def configure(owner, domains=("example.com",), **over):
    body = {"issuer": ISSUER, "client_id": CLIENT, "client_secret": "s3cret", "domains": list(domains), **over}
    r = owner.put("/api/v1/org/sso", headers=CSRF, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def sso_login(c, idp, email=None, org_id=None, code="good-code", **claims):
    body = {"org_id": org_id} if org_id else {"email": email}
    r = c.post("/api/v1/auth/sso/start", json=body)
    assert r.status_code == 200, r.text
    url = urllib.parse.urlsplit(r.json()["url"])
    q = dict(urllib.parse.parse_qsl(url.query))
    assert url.path == "/authorize" and q["code_challenge_method"] == "S256" and q["client_id"] == CLIENT
    idp.nonce = q["nonce"]
    idp.claims = {"email": email, **claims} if email else claims
    r = c.get("/api/v1/auth/sso/callback", params={"code": code, "state": q["state"]}, follow_redirects=False)
    assert r.status_code == 303
    loc = r.headers["location"]
    return None if loc == "/console" else dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(loc).query))["sso_error"]


# --------------------------------------------------------------- the flow
def test_member_signs_in_with_sso(idp, app):  # noqa: F811
    owner = setup_owner(app)
    invite_and_join(owner, app, "mia@example.com", "member")
    cfg = configure(owner)
    assert cfg["config"]["domains"] == ["example.com"] and "client_secret" not in json.dumps(cfg)
    assert cfg["callback_url"].endswith("/api/v1/auth/sso/callback")

    c = browser(app)
    assert sso_login(c, idp, "Mia@Example.com") is None
    me = c.get("/api/v1/me").json()
    assert me["role"] == "member" and me["user"]["email"] == "mia@example.com" and me["user"]["sso"] is True
    form, headers = idp.token_calls[-1]
    assert form["grant_type"] == "authorization_code" and len(form["code_verifier"]) > 40
    assert headers["Authorization"].startswith("Basic ") and "client_secret" not in form
    audit = owner.get("/api/v1/org/audit").json()
    assert any(e["action"] == "auth.sso_login" for e in audit["items"])


def test_sso_session_reaches_its_organisation_only(idp, app):  # noqa: F811
    """Another organisation's identity provider signs in an account that is a
    member elsewhere: the session must not reach the other organisation."""
    owner = setup_owner(app, "olive@example.com")
    acme = owner.get("/api/v1/me").json()["org"]["id"]
    mallory = invite_and_join(owner, app, "mallory@evil.test", "viewer")
    evil = mallory.post("/api/v1/orgs", headers=CSRF, json={"name": "Evil"}).json()["id"]
    mallory.post("/api/v1/auth/switch-org", headers=CSRF, json={"org_id": evil})
    configure(mallory, auto_join=True)

    victim = browser(app)
    assert sso_login(victim, idp, "olive@example.com", org_id=evil) is None
    me = victim.get("/api/v1/me").json()
    assert me["org"]["id"] == evil and me["role"] == "viewer"
    assert [o["id"] for o in me["user"]["orgs"]] == [evil]
    r = victim.post("/api/v1/auth/switch-org", headers=CSRF, json={"org_id": acme})
    assert r.status_code == 403
    # The owner's own password session is untouched.
    assert owner.get("/api/v1/me").json()["org"]["id"] == acme

    # Both organisations now list example.com: email discovery cannot choose.
    configure(owner)
    r = browser(app).post("/api/v1/auth/sso/start", json={"email": "olive@example.com"})
    assert r.status_code == 409


def test_not_a_member_without_auto_join(idp, app):  # noqa: F811
    owner = setup_owner(app)
    configure(owner)
    c = browser(app)
    err = sso_login(c, idp, "new@example.com")
    assert "not a member" in err
    assert c.get("/api/v1/me").status_code == 401
    events = owner.get("/api/v1/org/audit").json()["items"]
    assert any(e["action"] == "auth.sso_failed" for e in events)


def test_auto_join_creates_an_account_without_a_password(idp, app):  # noqa: F811
    owner = setup_owner(app)
    configure(owner, auto_join=True, default_role="member")
    c = browser(app)
    assert sso_login(c, idp, "nia@example.com", name="Nia North") is None
    me = c.get("/api/v1/me").json()
    assert me["role"] == "member" and me["user"]["name"] == "Nia North"
    r = browser(app).post("/api/v1/auth/login", json={"email": "nia@example.com", "password": "!sso"})
    assert r.status_code == 401


@pytest.mark.parametrize(("claims", "message"), [
    ({"email": "x@other.org"}, "not one of this organisation"),
    ({"email_verified": False}, "not verified"),
    ({"email": None}, "no email address"),
])
def test_claims_that_are_refused(idp, app, claims, message):  # noqa: F811
    owner = setup_owner(app)
    configure(owner, auto_join=True)
    c = browser(app)
    r = c.post("/api/v1/auth/sso/start", json={"org_id": owner.get("/api/v1/me").json()["org"]["id"]})
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.json()["url"]).query))
    idp.nonce, idp.claims = q["nonce"], {"email": "z@example.com", **claims}
    r = c.get("/api/v1/auth/sso/callback", params={"code": "good-code", "state": q["state"]}, follow_redirects=False)
    assert message in urllib.parse.unquote_plus(r.headers["location"])
    assert c.get("/api/v1/me").status_code == 401


def test_state_must_match_this_browser(idp, app):  # noqa: F811
    owner = setup_owner(app)
    configure(owner)
    c = browser(app)
    c.post("/api/v1/auth/sso/start", json={"email": "olive@example.com"})
    r = c.get("/api/v1/auth/sso/callback", params={"code": "good-code", "state": "forged"}, follow_redirects=False)
    assert "matched" in urllib.parse.unquote_plus(r.headers["location"])
    r = browser(app).get("/api/v1/auth/sso/callback", params={"code": "good-code", "state": "x"},
                         follow_redirects=False)
    assert "another browser" in urllib.parse.unquote_plus(r.headers["location"])


def test_provider_error_and_bad_code(idp, app):  # noqa: F811
    owner = setup_owner(app)
    configure(owner)
    assert "invalid_grant" in sso_login(browser(app), idp, "owner@example.com", code="bad")


# ----------------------------------------------------------- ID tokens
def verify(idp, token, nonce="n1"):
    return sso.verify_id_token(token, ISSUER, CLIENT, nonce, ISSUER + "/jwks")


@pytest.mark.parametrize("alg", ["RS256", "PS256", "ES256"])
def test_signature_algorithms(idp, alg):
    p = IdP(alg=alg)
    idp.providers[ISSUER] = p
    p.nonce = "n1"
    assert verify(p, p.sign({**json.loads(base64.urlsafe_b64decode(p.id_token().split(".")[1] + "==")),
                             "email": "a@example.com"}, alg=alg))["email"] == "a@example.com"


@pytest.mark.parametrize(("over", "message"), [
    ({"nonce": "other"}, "this sign-in"),
    ({"aud": "someone-else"}, "another application"),
    ({"aud": [CLIENT, "x"], "azp": "x"}, "another application"),
    ({"iss": "https://evil.example"}, "another issuer"),
    ({"exp": int(time.time()) - 600}, "expired"),
    ({"iat": int(time.time()) + 3600}, "future"),
    ({"sub": None}, "subject"),
])
def test_bad_claims(idp, over, message):
    idp.nonce = "n1"
    with pytest.raises(sso.SsoError, match=message):
        verify(idp, idp.id_token(**over))


def test_bad_signatures(idp):
    idp.nonce = "n1"
    good = idp.id_token()
    head, body, sig = good.split(".")
    tampered = json.loads(base64.urlsafe_b64decode(body + "=="))
    tampered["email"] = "ceo@example.com"
    for token in (f"{head}.{b64(json.dumps(tampered).encode())}.{sig}",
                  idp.sign(tampered, key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
                  idp.sign(tampered, kid="unknown")):
        with pytest.raises(sso.SsoError, match="signature"):
            verify(idp, token)
    for alg in ("none", "HS256"):
        with pytest.raises(sso.SsoError, match="not accepted"):
            verify(idp, idp.sign(tampered, alg=alg))
    with pytest.raises(sso.SsoError, match="malformed"):
        verify(idp, "abc.def")
    assert verify(idp, good)["sub"] == "user-123"


# ------------------------------------------------------- required SSO
def test_required_sso_blocks_passwords_except_owners(idp, app):  # noqa: F811
    owner = setup_owner(app)
    member = invite_and_join(owner, app, "mia@example.com", "member")
    configure(owner, required=True)
    assert member.get("/api/v1/me").status_code == 401  # an existing password session stops working
    r = browser(app).post("/api/v1/auth/login", json={"email": "mia@example.com", "password": PASSWORD})
    assert r.status_code == 403 and "single sign-on" in r.json()["detail"]
    ok = browser(app).post("/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert ok.status_code == 200  # owners keep their password, so a broken provider cannot lock everyone out
    c = browser(app)
    assert sso_login(c, idp, "mia@example.com") is None
    assert c.get("/api/v1/me").json()["role"] == "member"

    r = owner.post("/api/v1/org/invitations", headers=CSRF, json={"email": "ned@example.com", "role": "viewer"})
    token = r.json()["url"].split("token=")[1]
    out = browser(app).post("/api/v1/auth/links/accept", json={"token": token, "name": "Ned", "password": PASSWORD})
    assert out.status_code == 200 and out.json()["sso_required"] is True


# ------------------------------------------------------------ settings
def test_settings_rules(idp, app, monkeypatch):  # noqa: F811
    owner = setup_owner(app)
    admin = invite_and_join(owner, app, "ada@example.com", "admin")
    body = {"issuer": ISSUER, "client_id": CLIENT, "client_secret": "s", "domains": ["example.com"]}
    assert admin.put("/api/v1/org/sso", headers=CSRF, json=body).status_code == 403
    assert admin.get("/api/v1/org/sso").json()["config"] is None
    assert owner.put("/api/v1/org/sso", headers=CSRF, json={**body, "client_secret": None}).status_code == 422
    assert owner.put("/api/v1/org/sso", headers=CSRF, json={**body, "domains": ["not a domain"]}).status_code == 422
    assert owner.put("/api/v1/org/sso", headers=CSRF, json={**body, "default_role": "owner"}).status_code == 422
    assert owner.put("/api/v1/org/sso", headers=CSRF,
                     json={**body, "issuer": "http://idp.example.net"}).status_code == 422
    idp.discovery_issuer = "https://somewhere.else"
    r = owner.put("/api/v1/org/sso", headers=CSRF, json=body)
    assert r.status_code == 422 and "calls itself" in r.json()["detail"]
    idp.discovery_issuer = ISSUER
    configure(owner)
    configure(owner, client_secret=None, domains=["Example.com", "@corp.example.com"])  # keeps the secret
    assert admin.get("/api/v1/org/sso").json()["config"]["domains"] == ["corp.example.com", "example.com"]
    t = admin.post("/api/v1/org/sso/test", headers=CSRF).json()
    assert t["ok"] is True and t["keys"] == 1

    c = browser(app)
    assert sso_login(c, idp, "ada@example.com") is None
    assert owner.delete("/api/v1/org/sso", headers=CSRF).status_code == 204
    assert c.get("/api/v1/me").status_code == 401  # single sign-on sessions end with it

    monkeypatch.setattr(netcheck, "_resolve", lambda host: ["127.0.0.1"])
    sso.clear_cache()
    r = owner.put("/api/v1/org/sso", headers=CSRF, json=body)
    assert r.status_code == 422 and "loopback" in r.json()["detail"]


def test_deleting_the_organisation_removes_sso(idp, app):  # noqa: F811
    owner = setup_owner(app)
    configure(owner)
    c = browser(app)
    assert sso_login(c, idp, "owner@example.com") is None
    r = owner.request("DELETE", "/api/v1/org", headers=CSRF, json={"confirm": "Acme Labs"})
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/me").status_code == 401
