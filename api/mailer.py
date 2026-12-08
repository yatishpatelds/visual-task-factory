"""Outgoing email: invitation and password-reset links.

Settings (environment, or the .env file the server reads):
  SMTP_HOST      e.g. smtp.hostinger.com; without it, email is off and admins
                 copy links by hand as before
  SMTP_PORT      465 (implicit TLS, the default) or 587 (STARTTLS)
  SMTP_USER      the mailbox to sign in as
  SMTP_PASSWORD  its password
  SMTP_FROM      the sender shown, e.g. "Visual Task Factory <no-reply@example.com>";
                 defaults to SMTP_USER
  PUBLIC_URL     the address people open, e.g. https://vtf.example.com, used to
                 make links absolute; defaults to the address of the request

The server's certificate is always verified, against certifi's bundle.
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

import certifi

log = logging.getLogger("vtf.mail")
TIMEOUT = 20


class MailError(Exception):
    pass


def _setting(name: str, default: str = "") -> str:
    if name in os.environ:
        return os.environ[name].strip()
    from api.main import settings  # the .env file the API reads

    return settings().get(name, default).strip()


def enabled() -> bool:
    return bool(_setting("SMTP_HOST") and _setting("SMTP_USER") and _setting("SMTP_PASSWORD"))


def sender() -> str:
    return _setting("SMTP_FROM") or _setting("SMTP_USER")


def send(to: str, subject: str, text: str, html: str | None = None) -> None:
    """Send one message; raises MailError with a reason a person can act on."""
    if not enabled():
        raise MailError("Email is not configured on this server (SMTP_HOST, SMTP_USER, SMTP_PASSWORD)")
    host, port = _setting("SMTP_HOST"), int(_setting("SMTP_PORT", "465") or 465)
    user, password = _setting("SMTP_USER"), _setting("SMTP_PASSWORD")
    msg = EmailMessage()
    name, address = parseaddr(sender())
    msg["From"] = formataddr((name, address))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=address.split("@")[-1] or None)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    ctx = ssl.create_default_context(cafile=certifi.where())
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=TIMEOUT)
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT)
            server.starttls(context=ctx)
        with server:
            server.login(user, password)
            refused = server.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("The mail server refused the SMTP user or password") from exc
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"Could not send email: {type(exc).__name__}: {exc}") from exc
    if refused:
        raise MailError(f"The mail server refused the recipient {to}")
    log.info("sent %r to %s", subject, to)


def _html(paragraphs: list[str], url: str, button: str, footer: str) -> str:
    from html import escape

    body = "".join(f'<p style="margin:0 0 14px">{escape(p)}</p>' for p in paragraphs)
    return f"""<!doctype html><html><body style="margin:0;background:#f7f8fa;font-family:Arial,Helvetica,sans-serif;color:#0f1016">
<div style="max-width:520px;margin:32px auto;background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:28px">
<p style="margin:0 0 18px;font-weight:bold;font-size:16px">Visual Task Factory</p>{body}
<p style="margin:22px 0"><a href="{escape(url)}" style="background:#176eb8;color:#fff;text-decoration:none;padding:11px 18px;border-radius:8px;font-weight:bold;display:inline-block">{escape(button)}</a></p>
<p style="margin:0 0 14px;font-size:13px;color:#475569">Or open this link: <br><a href="{escape(url)}" style="color:#176eb8;word-break:break-all">{escape(url)}</a></p>
<p style="margin:18px 0 0;font-size:12px;color:#94a3b8">{escape(footer)}</p></div></body></html>"""


def invitation(to: str, org: str, role: str, inviter: str, url: str, days: int) -> None:
    lines = [f"{inviter} invited you to join {org} on Visual Task Factory as {role}.",
             "Visual Task Factory measures how accurately vision models read charts, invoices and diagrams."]
    footer = f"The link works once and expires in {days} days. If you did not expect this, ignore this email."
    send(to, f"You're invited to {org} on Visual Task Factory",
         "\n\n".join([*lines, f"Accept the invitation: {url}", footer]),
         _html(lines, url, "Accept invitation", footer))


def password_reset(to: str, org: str, url: str, hours: int) -> None:
    lines = [f"An admin of {org} created a link for you to set a new password on Visual Task Factory."]
    footer = (f"The link works once and expires in {hours} hours. Setting a new password signs you out "
              "everywhere. If you did not ask for this, tell your admin.")
    send(to, "Set a new Visual Task Factory password",
         "\n\n".join([*lines, f"Set a new password: {url}", footer]), _html(lines, url, "Set a new password", footer))


def test_message(to: str) -> None:
    send(to, "Visual Task Factory: test email",
         "This is a test email from your Visual Task Factory server. Email for invitations and password "
         "resets works.")
