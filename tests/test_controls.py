"""Security controls: your sessions, signing a member out, the organisation's
session policy, and exports of the audit log and of who has access."""

import csv
import io
import json
from datetime import timedelta

import pytest

pytest.importorskip("sqlalchemy")
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_accounts import CSRF, PASSWORD, app, browser, invite_and_join, setup_owner  # noqa: F401

from api import db as dbmod
from api.controls import safe_cell
from api.db import utcnow
from api.models import AuditEvent, Organization, UserSession


def sign_in(app, email):  # noqa: F811
    c = browser(app)
    assert c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    return c


def test_your_sessions(app):  # noqa: F811
    owner = setup_owner(app)
    laptop = sign_in(app, "owner@example.com")
    phone = sign_in(app, "owner@example.com")
    rows = owner.get("/api/v1/auth/sessions").json()
    assert len(rows) == 3 and sum(r["current"] for r in rows) == 1
    assert rows[0]["organisation"] == "Acme Labs"

    laptop_id = next(r["id"] for r in laptop.get("/api/v1/auth/sessions").json() if r["current"])
    assert owner.delete(f"/api/v1/auth/sessions/{laptop_id}", headers=CSRF).status_code == 204
    assert laptop.get("/api/v1/me").status_code == 401
    assert owner.post("/api/v1/auth/sessions/end-others", headers=CSRF).json() == {"ended": 1}
    assert phone.get("/api/v1/me").status_code == 401
    assert owner.get("/api/v1/me").status_code == 200

    other = invite_and_join(owner, app, "mia@example.com", "member")
    mine = next(r["id"] for r in owner.get("/api/v1/auth/sessions").json())
    assert other.delete(f"/api/v1/auth/sessions/{mine}", headers=CSRF).status_code == 404
    actions = [e["action"] for e in owner.get("/api/v1/org/audit").json()["items"]]
    assert "session.ended" in actions and "session.ended_others" in actions


def test_signing_a_member_out(app):  # noqa: F811
    owner = setup_owner(app)
    admin = invite_and_join(owner, app, "ada@example.com", "admin")
    member = invite_and_join(owner, app, "mia@example.com", "member")
    ids = {m["email"]: m["user_id"] for m in owner.get("/api/v1/org/members").json()}

    # Mia also works in another organisation: that session is not Acme's to end.
    other_org = member.post("/api/v1/orgs", headers=CSRF, json={"name": "Mia's lab"}).json()["id"]
    elsewhere = sign_in(app, "mia@example.com")
    elsewhere.post("/api/v1/auth/switch-org", headers=CSRF, json={"org_id": other_org})

    assert admin.post(f"/api/v1/org/members/{ids['mia@example.com']}/sign-out", headers=CSRF).json() == {"ended": 1}
    assert member.get("/api/v1/me").status_code == 401
    assert elsewhere.get("/api/v1/me").json()["org"]["id"] == other_org
    assert admin.post(f"/api/v1/org/members/{ids['owner@example.com']}/sign-out", headers=CSRF).status_code == 403
    assert owner.post(f"/api/v1/org/members/{ids['ada@example.com']}/sign-out", headers=CSRF).json() == {"ended": 1}
    assert admin.get("/api/v1/me").status_code == 401


def _age_sessions(**fields):
    with Session(dbmod.engine()) as s:
        for sess in s.scalars(select(UserSession)):
            for k, v in fields.items():
                setattr(sess, k, getattr(sess, k) - v)
        s.commit()


def test_session_policy(app):  # noqa: F811
    owner = setup_owner(app)
    admin = invite_and_join(owner, app, "ada@example.com", "admin")
    assert admin.get("/api/v1/org/security").json()["session_idle_minutes"] is None
    body = {"session_idle_minutes": 30, "session_max_hours": 8}
    assert admin.put("/api/v1/org/security", headers=CSRF, json=body).status_code == 403
    assert owner.put("/api/v1/org/security", headers=CSRF, json={"session_idle_minutes": 5}).status_code == 422
    assert owner.put("/api/v1/org/security", headers=CSRF, json={"session_max_hours": 400}).status_code == 422
    assert owner.put("/api/v1/org/security", headers=CSRF, json=body).json()["session_max_hours"] == 8

    _age_sessions(last_seen_at=timedelta(minutes=20))
    assert owner.get("/api/v1/me").status_code == 200  # 20 minutes idle is within 30

    _age_sessions(last_seen_at=timedelta(minutes=40))
    r = admin.get("/api/v1/me")
    assert r.status_code == 401 and "without activity" in r.json()["detail"]

    fresh = sign_in(app, "ada@example.com")
    assert fresh.get("/api/v1/me").status_code == 200
    with Session(dbmod.engine()) as s:
        s.execute(update(UserSession).values(created_at=utcnow() - timedelta(hours=9), last_seen_at=utcnow()))
        s.commit()
    r = fresh.get("/api/v1/me")
    assert r.status_code == 401 and "8 hours" in r.json()["detail"]

    owner = sign_in(app, "owner@example.com")
    owner.put("/api/v1/org/security", headers=CSRF, json={})
    with Session(dbmod.engine()) as s:
        org = s.scalars(select(Organization)).first()
        assert org.session_idle_minutes is None and org.session_max_hours is None
    assert any(e["action"] == "org.security_policy" for e in owner.get("/api/v1/org/audit").json()["items"])


def test_audit_export(app):  # noqa: F811
    owner = setup_owner(app)
    viewer = invite_and_join(owner, app, "vic@example.com", "viewer")
    with Session(dbmod.engine()) as s:
        org_id = s.scalars(select(Organization.id)).first()
        s.add(AuditEvent(org_id=org_id, actor="x", action="test.formula", target="=HYPERLINK(\"http://evil\")",
                         created_at=utcnow() - timedelta(days=10)))
        s.commit()
    assert viewer.get("/api/v1/org/audit/export").status_code == 403

    r = owner.get("/api/v1/org/audit/export")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows[0]["action"] == "test.formula" and rows[0]["target"].startswith("'=")  # oldest first, made safe
    assert {"account.setup", "member.joined"} <= {x["action"] for x in rows}

    recent = (utcnow() - timedelta(days=1)).date().isoformat()
    lines = owner.get(f"/api/v1/org/audit/export?since={recent}&format=jsonl").text.splitlines()
    events = [json.loads(x) for x in lines]
    assert events and "test.formula" not in {e["action"] for e in events}
    old = owner.get(f"/api/v1/org/audit/export?until={(utcnow() - timedelta(days=5)).date()}&format=jsonl").text
    assert [json.loads(x)["action"] for x in old.splitlines()] == ["test.formula"]
    assert owner.get("/api/v1/org/audit/export?format=xml").status_code == 422
    assert any(e["action"] == "audit.exported" for e in owner.get("/api/v1/org/audit").json()["items"])


def test_access_review(app):  # noqa: F811
    owner = setup_owner(app)
    viewer = invite_and_join(owner, app, "vic@example.com", "viewer")
    owner.post("/api/v1/org/api-tokens", headers=CSRF, json={"name": "CI", "role": "member"})
    assert viewer.get("/api/v1/org/access-review.csv").status_code == 403
    rows = list(csv.DictReader(io.StringIO(owner.get("/api/v1/org/access-review.csv").text)))
    members = {r["email"]: r for r in rows if r["kind"] == "member"}
    assert members["owner@example.com"]["role"] == "owner" and members["vic@example.com"]["open_sessions"] == "1"
    assert [r["name"] for r in rows if r["kind"] == "api_token"] == ["CI"]
    assert any(e["action"] == "access_review.exported" for e in owner.get("/api/v1/org/audit").json()["items"])


def test_safe_cell():
    assert safe_cell("=1+1") == "'=1+1" and safe_cell("-2") == "'-2" and safe_cell("@x") == "'@x"
    assert safe_cell("plain") == "plain" and safe_cell(-2) == -2 and safe_cell(None) is None
