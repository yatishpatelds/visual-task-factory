"""Accounts and organisations: setup, sign-in, sessions, roles, invitations,
reset links, API tokens, isolation between organisations, and the audit log."""

import pytest

pytest.importorskip("sqlalchemy")
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from api import auth, main
from api import db as dbmod
from api.models import Base

ADMIN = "test-admin-token"
CSRF = {"X-VTF-CSRF": "1"}
PASSWORD = "correct horse battery"


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'vtf.db'}")
    monkeypatch.setenv("VTF_ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("VTF_SECRET_KEY", Fernet.generate_key().decode())
    dbmod.reset_engine()
    Base.metadata.create_all(dbmod.engine())
    auth.login_failures.clear()
    yield main.app
    dbmod.reset_engine()


def browser(app) -> TestClient:
    """A separate browser: its own cookie jar."""
    return TestClient(app)


def setup_owner(app, email="owner@example.com") -> TestClient:
    c = browser(app)
    r = c.post("/api/v1/auth/setup", json={"setup_token": ADMIN, "email": email, "name": "Olive Owner",
                                           "password": PASSWORD, "org_name": "Acme Labs"})
    assert r.status_code == 201, r.text
    return c


def invite_and_join(owner: TestClient, app, email: str, role: str, name="New Person") -> TestClient:
    r = owner.post("/api/v1/org/invitations", headers=CSRF, json={"email": email, "role": role})
    assert r.status_code == 201, r.text
    token = r.json()["url"].split("token=")[1]
    c = browser(app)
    r = c.post("/api/v1/auth/links/accept", json={"token": token, "name": name, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


# -------------------------------------------------------------------- setup
def test_setup_creates_the_first_owner_once(app):
    c = browser(app)
    assert c.get("/api/v1/auth/status").json()["needs_setup"] is True
    bad = c.post("/api/v1/auth/setup", json={"setup_token": "wrong", "email": "a@b.co", "name": "A",
                                             "password": PASSWORD, "org_name": "X"})
    assert bad.status_code == 401
    owner = setup_owner(app)
    me = owner.get("/api/v1/me").json()
    assert me["role"] == "owner" and me["org"]["name"] == "Acme Labs" and me["user"]["email"] == "owner@example.com"
    assert c.get("/api/v1/auth/status").json()["needs_setup"] is False
    again = c.post("/api/v1/auth/setup", json={"setup_token": ADMIN, "email": "x@y.co", "name": "X",
                                               "password": PASSWORD, "org_name": "X"})
    assert again.status_code == 409


def test_a_short_password_is_refused(app):
    r = browser(app).post("/api/v1/auth/setup", json={"setup_token": ADMIN, "email": "a@b.co", "name": "A",
                                                      "password": "short", "org_name": "X"})
    assert r.status_code == 422


# ------------------------------------------------------------------ sign-in
def test_sign_in_and_out(app):
    setup_owner(app)
    c = browser(app)
    assert c.get("/api/v1/me").status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "nope"}).status_code == 401
    r = c.post("/api/v1/auth/login", json={"email": "  OWNER@example.com ", "password": PASSWORD})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/v1/me").status_code == 200
    c.post("/api/v1/auth/logout")
    assert c.get("/api/v1/me").status_code == 401


def test_repeated_failures_are_slowed_down(app):
    setup_owner(app)
    c = browser(app)
    for _ in range(10):
        c.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong"})
    r = c.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    assert r.status_code == 429


def test_changes_from_a_browser_need_the_csrf_header(app):
    owner = setup_owner(app)
    body = {"name": "Q1", "families": ["charts"], "per_family": 1}
    assert owner.post("/api/v1/task-sets", json=body).status_code == 403
    assert owner.post("/api/v1/task-sets", json=body, headers=CSRF).status_code == 201


def test_changing_the_password_signs_out_other_browsers(app):
    owner = setup_owner(app)
    other = browser(app)
    other.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    r = owner.post("/api/v1/auth/password", headers=CSRF,
                   json={"current_password": PASSWORD, "password": "a new long password"})
    assert r.status_code == 204
    assert owner.get("/api/v1/me").status_code == 200
    assert other.get("/api/v1/me").status_code == 401


# -------------------------------------------------------------------- roles
def test_each_role_can_do_only_its_share(app):
    owner = setup_owner(app)
    viewer = invite_and_join(owner, app, "viewer@example.com", "viewer")
    member = invite_and_join(owner, app, "member@example.com", "member")
    conn = {"name": "M", "endpoint": "https://e.example.com", "model": "m", "api_key": "sk-test-0000"}
    body = {"name": "S", "families": ["charts"], "per_family": 1}

    assert viewer.get("/api/v1/task-sets").status_code == 200
    assert viewer.post("/api/v1/task-sets", json=body, headers=CSRF).status_code == 403
    assert member.post("/api/v1/task-sets", json=body, headers=CSRF).status_code == 201
    assert member.post("/api/v1/connections", json=conn, headers=CSRF).status_code == 403
    assert owner.post("/api/v1/connections", json=conn, headers=CSRF).status_code == 201
    assert member.get("/api/v1/org/members").status_code == 200
    assert member.post("/api/v1/org/invitations", headers=CSRF, json={"email": "x@y.co"}).status_code == 403


def test_admins_cannot_make_admins_or_remove_owners(app):
    owner = setup_owner(app)
    admin = invite_and_join(owner, app, "admin@example.com", "admin")
    member = invite_and_join(owner, app, "member@example.com", "member")
    ids = {m["email"]: m["user_id"] for m in owner.get("/api/v1/org/members").json()}

    assert admin.post("/api/v1/org/invitations", headers=CSRF,
                      json={"email": "x@y.co", "role": "admin"}).status_code == 403
    assert admin.patch(f"/api/v1/org/members/{ids['member@example.com']}", headers=CSRF,
                       json={"role": "admin"}).status_code == 403
    assert admin.patch(f"/api/v1/org/members/{ids['member@example.com']}", headers=CSRF,
                       json={"role": "viewer"}).status_code == 200
    assert admin.delete(f"/api/v1/org/members/{ids['owner@example.com']}", headers=CSRF).status_code == 403
    # The last owner cannot step down.
    assert owner.patch(f"/api/v1/org/members/{ids['owner@example.com']}", headers=CSRF,
                       json={"role": "admin"}).status_code == 409
    # A removed member is signed out of the organisation at once.
    assert owner.delete(f"/api/v1/org/members/{ids['member@example.com']}", headers=CSRF).status_code == 204
    assert member.get("/api/v1/me").status_code == 401


# -------------------------------------------------------------------- links
def test_an_invitation_works_once(app):
    owner = setup_owner(app)
    token = owner.post("/api/v1/org/invitations", headers=CSRF,
                       json={"email": "Jo@Example.com", "role": "member"}).json()["url"].split("token=")[1]
    c = browser(app)
    info = c.get(f"/api/v1/auth/links/{token}").json()
    assert info == {"kind": "invite", "email": "jo@example.com", "org": "Acme Labs", "role": "member",
                    "has_account": False}
    assert c.post("/api/v1/auth/links/accept", json={"token": token, "name": "Jo", "password": PASSWORD}).status_code == 200
    assert c.get("/api/v1/me").json()["role"] == "member"
    assert browser(app).get(f"/api/v1/auth/links/{token}").status_code == 404


def test_an_existing_account_joins_a_second_organisation(app):
    owner = setup_owner(app)
    jo = invite_and_join(owner, app, "jo@example.com", "member")
    new_org = jo.post("/api/v1/orgs", headers=CSRF, json={"name": "Jo's Lab"}).json()
    # Jo invites the owner into Jo's Lab; the owner accepts with their existing password.
    jo.post("/api/v1/auth/switch-org", headers=CSRF, json={"org_id": new_org["id"]})
    assert jo.get("/api/v1/me").json()["role"] == "owner"
    token = jo.post("/api/v1/org/invitations", headers=CSRF,
                    json={"email": "owner@example.com", "role": "viewer"}).json()["url"].split("token=")[1]
    assert browser(app).post("/api/v1/auth/links/accept", json={"token": token, "password": "wrong"}).status_code == 403
    assert owner.post("/api/v1/auth/links/accept", json={"token": token, "password": PASSWORD}).status_code == 200
    orgs = {o["name"]: o["role"] for o in owner.get("/api/v1/me").json()["user"]["orgs"]}
    assert orgs == {"Acme Labs": "owner", "Jo's Lab": "viewer"}


def test_a_reset_link_sets_a_new_password(app):
    owner = setup_owner(app)
    jo = invite_and_join(owner, app, "jo@example.com", "member")
    jo_id = next(m["user_id"] for m in owner.get("/api/v1/org/members").json() if m["email"] == "jo@example.com")
    token = owner.post(f"/api/v1/org/members/{jo_id}/reset-link", headers=CSRF).json()["url"].split("token=")[1]
    c = browser(app)
    assert c.post("/api/v1/auth/links/accept", json={"token": token, "password": "a brand new password"}).status_code == 200
    assert jo.get("/api/v1/me").status_code == 401  # old sessions end
    login = browser(app).post("/api/v1/auth/login", json={"email": "jo@example.com", "password": "a brand new password"})
    assert login.status_code == 200


# --------------------------------------------------------------- isolation
def test_organisations_never_see_each_others_data(app, monkeypatch):
    from api import runner, worker

    monkeypatch.setattr(runner, "make_client", lambda model: None)
    monkeypatch.setattr(runner, "_ask", lambda client, model, task, temperature=0: {
        "reply": "Answer: 1", "error": None, "seconds": 0.1, "input_tokens": 1, "output_tokens": 1, "finish": "stop"})
    owner = setup_owner(app)
    conn = owner.post("/api/v1/connections", headers=CSRF, json={
        "name": "Acme model", "endpoint": "https://e.example.com", "model": "m", "api_key": "sk-1234567"}).json()
    acme_set = owner.post("/api/v1/task-sets", headers=CSRF, json={"name": "Acme set", "families": ["charts"],
                                                                    "per_family": 1}).json()
    while worker.run_once():
        pass
    run = owner.post("/api/v1/runs", headers=CSRF,
                     json={"task_set_id": acme_set["id"], "connection_ids": [conn["id"]]}).json()
    while worker.run_once():
        pass
    owner.post("/api/v1/org/api-tokens", headers=CSRF, json={"name": "Acme CI", "role": "viewer"})
    sched = owner.post("/api/v1/schedules", headers=CSRF, json={
        "name": "Acme nightly", "task_set_id": acme_set["id"], "connection_ids": [conn["id"]]}).json()
    hook = owner.post("/api/v1/webhooks", headers=CSRF, json={
        "name": "Acme hook", "url": "https://hooks.example.com/acme", "events": ["run.finished"]}).json()

    other = owner.post("/api/v1/orgs", headers=CSRF, json={"name": "Other"}).json()
    owner.post("/api/v1/auth/switch-org", headers=CSRF, json={"org_id": other["id"]})
    for path in ("/connections", "/task-sets", "/runs", "/org/api-tokens", "/schedules", "/webhooks"):
        assert owner.get(f"/api/v1{path}").json() == [], path
    assert all("Acme" not in (e["target"] or "") for e in owner.get("/api/v1/org/audit").json()["items"])
    for path in (f"/task-sets/{acme_set['id']}", f"/task-sets/{acme_set['id']}/tasks", f"/runs/{run['id']}",
                 f"/runs/{run['id']}/summary", f"/runs/{run['id']}/results", f"/runs/{run['id']}/export.csv",
                 f"/schedules/{sched['id']}", f"/webhooks/{hook['id']}/deliveries"):
        assert owner.get(f"/api/v1{path}").status_code == 404, path
    for method, path in (("POST", f"/connections/{conn['id']}/test"), ("DELETE", f"/connections/{conn['id']}"),
                         ("POST", f"/runs/{run['id']}/cancel"), ("POST", f"/runs/{run['id']}/resume"),
                         ("POST", f"/runs/{run['id']}/retry-errors"), ("POST", f"/schedules/{sched['id']}/run-now"),
                         ("DELETE", f"/schedules/{sched['id']}"), ("POST", f"/webhooks/{hook['id']}/test"),
                         ("POST", f"/webhooks/{hook['id']}/rotate-secret"), ("DELETE", f"/webhooks/{hook['id']}")):
        assert owner.request(method, f"/api/v1{path}", headers=CSRF).status_code == 404, path
    assert owner.post("/api/v1/runs", headers=CSRF, json={
        "task_set_id": acme_set["id"], "connection_ids": [conn["id"]]}).status_code == 404
    assert owner.post("/api/v1/schedules", headers=CSRF, json={
        "name": "x", "task_set_id": acme_set["id"], "connection_ids": [conn["id"]]}).status_code == 404


# --------------------------------------------------------------- API tokens
def test_an_api_token_acts_with_its_role_until_revoked(app):
    owner = setup_owner(app)
    made = owner.post("/api/v1/org/api-tokens", headers=CSRF, json={"name": "CI", "role": "member"}).json()
    token = made["token"]
    assert token.startswith("vtf_") and made["prefix"] == token[:8]
    assert "token" not in owner.get("/api/v1/org/api-tokens").json()[0]
    bot = browser(app)
    h = {"Authorization": f"Bearer {token}"}
    assert bot.get("/api/v1/me", headers=h).json()["role"] == "member"
    # No CSRF header needed: a token cannot be sent by another site's page.
    assert bot.post("/api/v1/task-sets", headers=h, json={"name": "From CI", "families": ["charts"],
                                                          "per_family": 1}).status_code == 201
    assert bot.get("/api/v1/org/api-tokens", headers=h).status_code == 403
    owner.delete(f"/api/v1/org/api-tokens/{made['id']}", headers=CSRF)
    assert bot.get("/api/v1/me", headers=h).status_code == 401


# -------------------------------------------------------------------- audit
def test_the_audit_log_records_who_did_what(app):
    owner = setup_owner(app)
    invite_and_join(owner, app, "jo@example.com", "member")
    browser(app).post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "wrong"})
    actions = [e["action"] for e in owner.get("/api/v1/org/audit").json()["items"]]
    assert actions[:2] == ["member.joined", "member.invited"] and "account.setup" in actions


def test_passwords_are_hashed_with_a_salt():
    a, b = auth.hash_password("same password"), auth.hash_password("same password")
    assert a != b and a.startswith("scrypt$")
    assert auth.verify_password("same password", a) and not auth.verify_password("other", a)
    assert not auth.verify_password("x", "not-a-hash")
