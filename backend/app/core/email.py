"""Sending email through one of four "backends", chosen with EMAIL_BACKEND.

console  print it in the logs (default, needs nothing)
smtp     any SMTP server, for example the Mailpit container used locally
resend   resend.com HTTP API
brevo    brevo.com HTTP API

The HTTP APIs matter because some free hosts block the normal SMTP ports.
"""

import logging
import smtplib
from email.message import EmailMessage

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


class EmailError(Exception):
    """The email could not be sent. Callers retry later."""


def send_email(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    try:
        match settings.email_backend:
            case "console":
                print(
                    f"\n----- EMAIL (console backend) -----\nTo: {to}\nSubject: {subject}\n\n"
                    f"{body}\n-----------------------------------\n",
                    flush=True,
                )
            case "smtp":
                _send_smtp(to, subject, body)
            case "resend":
                _post(
                    "https://api.resend.com/emails",
                    {"Authorization": f"Bearer {settings.resend_api_key}"},
                    {
                        "from": f"{settings.email_from_name} <{settings.email_from}>",
                        "to": [to],
                        "subject": subject,
                        "text": body,
                    },
                )
            case "brevo":
                _post(
                    "https://api.brevo.com/v3/smtp/email",
                    {"api-key": settings.brevo_api_key},
                    {
                        "sender": {
                            "name": settings.email_from_name,
                            "email": settings.email_from,
                        },
                        "to": [{"email": to}],
                        "subject": subject,
                        "textContent": body,
                    },
                )
    except (OSError, smtplib.SMTPException, httpx.HTTPError) as exc:
        raise EmailError(_describe(exc)) from exc
    logger.info("email sent", extra={"backend": settings.email_backend, "subject": subject})


def _send_smtp(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    message = EmailMessage()
    message["From"] = f"{settings.email_from_name} <{settings.email_from}>"
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        if settings.smtp_starttls:
            server.starttls()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(message)


def _post(url: str, headers: dict[str, str], payload: dict[str, object]) -> None:
    httpx.post(url, headers=headers, json=payload, timeout=10).raise_for_status()


def _describe(exc: Exception) -> str:
    """A short reason that is safe to store: no keys and no message contents."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"provider returned HTTP {exc.response.status_code}"
    return type(exc).__name__
