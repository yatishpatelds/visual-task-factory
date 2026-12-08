"""Shared test settings."""

import pytest


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    # The repository's .env may hold real SMTP settings: tests never send email
    # unless a test turns it on and replaces the SMTP connection itself.
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "PUBLIC_URL"):
        monkeypatch.setenv(name, "")
