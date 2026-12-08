"""Email: invitation and reset links are sent when SMTP is configured, the
console still gets the link, and failures are reported, never raised."""

import smtplib
from typing import ClassVar

import pytest

pytest.importorskip("sqlalchemy")
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from api import auth, mailer, main
from api import db as dbmod
from api.models import Base

ADMIN = "test-admin-token"
CSRF = {"X-VTF-CSRF": "1"}
PASSWORD = "correct horse battery"


class FakeSMTP:
    """Stands in for smtplib.SMTP_SSL / SMTP: records what would be sent."""

    sent: ClassVar[list] = []
    fail_login = False

    def __init__(self, host, port, context=None, timeout=None):
        self.host, self.port = host, port
        self.started_tls = False

    def starttls(self, context=None):
        self.started_tls = True

    def login(self, user, password):
        if FakeSMTP.fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
        self.user = user

    def send_message(self, msg):
        FakeSMTP.sent.append((self, msg))
        return {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.sent, FakeSMTP.fail_login = [], False
    monkeypatch.setattr(mailer.smtplib, "SMTP_SSL", FakeSMTP)
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "465")
    monkeypatch.setenv("SMTP_USER", "no-reply@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("SMTP_FROM", "Visual Task Factory <no-reply@example.com>")
    monkeypatch.setenv("PUBLIC_URL", "https://vtf.example.com/")
    return FakeSMTP


@pytest.fixture
def owner(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'vtf.db'}")
    monkeypatch.setenv("VTF_ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("VTF_SECRET_KEY", Fernet.generate_key().decode())
    dbmod.reset_engine()
    Base.metadata.create_all(dbmod.engine())
    auth.login_failures.clear()
    c = TestClient(main.app)
    assert c.post("/api/v1/auth/setup", json={"setup_token": ADMIN, "email": "owner@example.com",
                                              "name": "Olive Owner", "password": PASSWORD,
                                              "org_name": "Acme Labs"}).status_code == 201
    yield c
    dbmod.reset_engine()


def body(msg) -> str:
    return msg.get_body(preferencelist=("plain",)).get_content()


def test_an_invitation_is_emailed_with_an_absolute_link(owner, smtp):
    r = owner.post("/api/v1/org/invitations", headers=CSRF, json={"email": "jo@example.com", "role": "member"}).json()
    assert r["emailed"] is True and r["email_error"] is None and r["url"].startswith("/console/accept?token=")
    (server, msg), = smtp.sent
    assert (server.host, server.port, server.user) == ("smtp.example.com", 465, "no-reply@example.com")
    assert msg["To"] == "jo@example.com" and "Acme Labs" in msg["Subject"]
    assert msg["From"] == "Visual Task Factory <no-reply@example.com>"
    text = body(msg)
    assert "https://vtf.example.com" + r["url"] in text and "Olive Owner" in text and "as member" in text
    assert msg.get_body(preferencelist=("html",)) is not None
    actions = [e["action"] for e in owner.get("/api/v1/org/audit").json()["items"]]
    assert "member.invitation_emailed" in actions


def test_the_admin_can_choose_not_to_email(owner, smtp):
    r = owner.post("/api/v1/org/invitations", headers=CSRF,
                   json={"email": "jo@example.com", "send_email": False}).json()
    assert r["emailed"] is False and smtp.sent == []


def test_a_reset_link_is_emailed(owner, smtp):
    smtp_off = owner.post("/api/v1/org/invitations", headers=CSRF, json={"email": "jo@example.com"}).json()
    token = smtp_off["url"].split("token=")[1]
    TestClient(main.app).post("/api/v1/auth/links/accept", json={"token": token, "name": "Jo", "password": PASSWORD})
    jo = next(m for m in owner.get("/api/v1/org/members").json() if m["email"] == "jo@example.com")
    smtp.sent.clear()
    r = owner.post(f"/api/v1/org/members/{jo['user_id']}/reset-link", headers=CSRF).json()
    assert r["emailed"] is True
    (_, msg), = smtp.sent
    assert msg["To"] == "jo@example.com" and msg["Subject"] == "Set a new Visual Task Factory password"
    assert "https://vtf.example.com/console/accept?token=" in body(msg)


def test_a_mail_failure_still_returns_the_link(owner, smtp):
    smtp.fail_login = True
    r = owner.post("/api/v1/org/invitations", headers=CSRF, json={"email": "jo@example.com"})
    assert r.status_code == 201
    out = r.json()
    assert out["emailed"] is False and "refused the SMTP user or password" in out["email_error"]
    assert out["url"]


def test_without_smtp_nothing_is_sent(owner):
    r = owner.post("/api/v1/org/invitations", headers=CSRF, json={"email": "jo@example.com"}).json()
    assert r["emailed"] is False and r["email_error"] is None
    assert owner.get("/api/v1/me").json()["mail_enabled"] is False
    assert owner.post("/api/v1/org/test-email", headers=CSRF).status_code == 503


def test_an_admin_can_send_a_test_email_to_themselves(owner, smtp):
    assert owner.get("/api/v1/me").json()["mail_enabled"] is True
    r = owner.post("/api/v1/org/test-email", headers=CSRF)
    assert r.json() == {"sent_to": "owner@example.com"}
    assert smtp.sent[0][1]["To"] == "owner@example.com"


def test_port_587_uses_starttls(owner, smtp, monkeypatch):
    monkeypatch.setenv("SMTP_PORT", "587")
    owner.post("/api/v1/org/test-email", headers=CSRF)
    assert smtp.sent[0][0].started_tls is True
