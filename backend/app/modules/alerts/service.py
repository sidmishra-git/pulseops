"""Alert emails, using the "outbox" pattern.

1. When an incident opens or resolves, we INSERT rows into alert_events in the same
   transaction. Either both are saved or neither is, so an alert cannot be forgotten.
2. A worker sends the email afterwards. If the email provider is down, the incident is
   still recorded, and the row is retried later with growing delays.

Delivery is "at least once": if a worker dies after the provider accepted the email but
before we saved that fact, the email can be sent a second time.
"""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import telemetry
from app.core.email import EmailError, send_email
from app.database import SessionLocal
from app.models import AlertEvent, Incident, Monitor, NotificationChannel, utcnow

MAX_ATTEMPTS = 5
FIRST_RETRY_SECONDS = 30  # then 60, 120, 240
LEASE_SECONDS = 120  # how long one worker "owns" an alert while sending it


def create_alert_events(
    db: Session, incident: Incident, organization_id: uuid.UUID, event_type: str
) -> list[uuid.UUID]:
    """Add one pending alert per verified email address. The caller commits."""
    channel_ids = db.scalars(
        select(NotificationChannel.id).where(
            NotificationChannel.organization_id == organization_id,
            NotificationChannel.verified,
            NotificationChannel.removed_at.is_(None),
        )
    ).all()
    created = []
    for channel_id in channel_ids:
        statement = (
            insert(AlertEvent)
            .values(incident_id=incident.id, channel_id=channel_id, event_type=event_type)
            .on_conflict_do_nothing(constraint="uq_alert_events_once")  # never twice
            .returning(AlertEvent.id)
        )
        if alert_id := db.scalar(statement):
            created.append(alert_id)
    return created


def due_alert_ids(db: Session, limit: int = 100) -> list[uuid.UUID]:
    """Alerts that are waiting, or whose sender seems to have died."""
    return list(
        db.scalars(
            select(AlertEvent.id)
            .where(
                AlertEvent.delivery_status.in_(("pending", "sending")),
                AlertEvent.next_attempt_at <= utcnow(),
            )
            .order_by(AlertEvent.next_attempt_at)
            .limit(limit)
        )
    )


def deliver_alert(alert_id: uuid.UUID) -> str:
    """Send one alert. Returns 'sent', 'retry', 'failed' or 'skipped'."""
    message = _claim(alert_id)
    if message is None:
        return "skipped"
    try:
        send_email(*message)  # no database transaction is open during this call
    except EmailError as exc:
        return _record_failure(alert_id, str(exc))
    with SessionLocal() as db:
        alert = db.get_one(AlertEvent, alert_id)
        alert.delivery_status = "sent"
        alert.sent_at = utcnow()
        alert.last_error = None
        db.commit()
    telemetry.alerts_total.add(1, {"result": "sent"})
    return "sent"


def _claim(alert_id: uuid.UUID) -> tuple[str, str, str] | None:
    """Take ownership of an alert so that two workers never send it together."""
    with SessionLocal() as db:
        # skip_locked: if another worker is claiming this row right now, leave it.
        alert = db.scalar(
            select(AlertEvent).where(AlertEvent.id == alert_id).with_for_update(skip_locked=True)
        )
        now = utcnow()
        if (
            alert is None
            or alert.delivery_status in ("sent", "failed")
            or alert.next_attempt_at > now
        ):
            return None
        if alert.channel.removed_at is not None:
            alert.delivery_status = "failed"
            alert.last_error = "email address was removed"
            db.commit()
            return None

        alert.delivery_status = "sending"
        alert.attempt_count += 1
        alert.next_attempt_at = now + timedelta(seconds=LEASE_SECONDS)
        incident = alert.incident
        monitor = db.get_one(Monitor, incident.monitor_id)
        subject, body = compose(alert.event_type, incident, monitor)
        destination = alert.channel.destination
        db.commit()
    return destination, subject, body


def compose(event_type: str, incident: Incident, monitor: Monitor) -> tuple[str, str]:
    link = f"{get_settings().base_url}/incidents/{incident.id}"
    started = incident.started_at.strftime("%Y-%m-%d %H:%M:%S UTC")
    name = " ".join(monitor.name.split())  # no line breaks inside an email subject
    if event_type == "outage":
        return (
            f"[PulseOps] DOWN: {name}",
            f"{name} is failing its health checks.\n\nURL: {monitor.url}\n"
            f"Failing since: {started}\n\nDetails: {link}\n",
        )
    minutes = 0.0
    if incident.resolved_at:
        minutes = (incident.resolved_at - incident.started_at).total_seconds() / 60
    return (
        f"[PulseOps] RECOVERED: {name}",
        f"{name} is healthy again.\n\nURL: {monitor.url}\nOutage started: {started}\n"
        f"Duration: {minutes:.1f} minutes\n\nDetails: {link}\n",
    )


def _record_failure(alert_id: uuid.UUID, reason: str) -> str:
    with SessionLocal() as db:
        alert = db.get_one(AlertEvent, alert_id)
        alert.last_error = reason[:200]
        if alert.attempt_count >= MAX_ATTEMPTS:
            alert.delivery_status = "failed"
            outcome = "failed"
        else:
            alert.delivery_status = "pending"
            delay = FIRST_RETRY_SECONDS * 2 ** (alert.attempt_count - 1)  # exponential backoff
            alert.next_attempt_at = utcnow() + timedelta(seconds=delay)
            outcome = "retry"
        db.commit()
    telemetry.alerts_total.add(1, {"result": outcome})
    return outcome
