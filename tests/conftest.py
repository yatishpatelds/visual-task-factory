"""Shared test settings."""

import pytest


@pytest.fixture(autouse=True)
def no_real_email(monkeypatch):
    # The repository's .env may hold real SMTP settings: tests never send email
    # unless a test turns it on and replaces the SMTP connection itself.
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "PUBLIC_URL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("ALLOW_PRIVATE_ENDPOINTS", "")


@pytest.fixture(autouse=True)
def no_real_dns(monkeypatch):
    # Host names in tests are not looked up: tests run offline and the same
    # everywhere. Tests of the endpoint check give their own answers.
    try:
        from api import netcheck
    except ImportError:  # the pipeline's tests run without the API's packages
        return
    monkeypatch.setattr(netcheck, "_resolve", lambda host: [])
