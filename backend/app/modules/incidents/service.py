"""Applies the state machine to the database and lists incidents.

The functions that change things do NOT commit. The caller commits, so the check
result, the monitor state, the incident and the alert rows are saved together.
"""

import uuid
from datetime import datetime

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.errors import NotFound
from app.core.pagination import decode_cursor, encode_cursor
from app.models import AlertEvent, Incident, Monitor, MonitorCheck, NotificationChannel, User
from app.modules.alerts import service as alerts
from app.modules.incidents.state_machine import Action, State, next_state
from app.modules.organizations.permissions import user_organization_ids


def apply_result(db: Session, monitor: Monitor, ok: bool, now: datetime) -> list[uuid.UUID]:
    """Move the monitor to its next state. The monitor row must already be locked."""
    settings = get_settings()
    if not ok and monitor.consecutive_failures == 0:
        monitor.failing_since = now

    step = next_state(
        State(monitor.state),
        monitor.consecutive_failures,
        monitor.consecutive_successes,
        ok,
        settings.failure_threshold,
        settings.recovery_threshold,
    )
    incident = open_incident(db, monitor.id)
    monitor.state = step.state
    monitor.consecutive_failures = step.failures
    monitor.consecutive_successes = step.successes

    if step.action == Action.OPEN_INCIDENT:
        # The outage began at the first failure, not at the one that convinced us.
        incident = Incident(
            monitor_id=monitor.id,
            status="open",
            started_at=monitor.failing_since or now,
            failure_count=step.failures,
        )
        db.add(incident)
        db.flush()
        return alerts.create_alert_events(db, incident, monitor.organization_id, "outage")

    if incident:
        if ok:
            incident.recovery_count += 1
        else:
            incident.failure_count += 1
            incident.recovery_count = 0
        if step.action == Action.RESOLVE_INCIDENT:
            incident.status = "resolved"
            incident.resolved_at = now
            monitor.failing_since = None
            return alerts.create_alert_events(db, incident, monitor.organization_id, "recovery")

    if step.state == State.HEALTHY:
        monitor.failing_since = None
    return []


def open_incident(db: Session, monitor_id: uuid.UUID) -> Incident | None:
    return db.scalar(
        select(Incident).where(Incident.monitor_id == monitor_id, Incident.status == "open")
    )


def reset_monitor(db: Session, monitor: Monitor, now: datetime) -> None:
    """Used when a monitor is paused or deleted: stop the incident without calling it fixed."""
    incident = open_incident(db, monitor.id)
    if incident:
        incident.status = "closed"
        incident.resolved_at = now
    monitor.state = State.HEALTHY
    monitor.consecutive_failures = 0
    monitor.consecutive_successes = 0
    monitor.failing_since = None


def _summary(incident: Incident, monitor_name: str) -> dict:
    return {
        "id": incident.id,
        "monitor_id": incident.monitor_id,
        "monitor_name": monitor_name,
        "status": incident.status,
        "started_at": incident.started_at,
        "resolved_at": incident.resolved_at,
        "failure_count": incident.failure_count,
        "recovery_count": incident.recovery_count,
    }


def list_incidents(
    db: Session,
    user: User,
    *,
    organization_id: uuid.UUID | None,
    monitor_id: uuid.UUID | None,
    status: str | None,
    cursor: str | None,
    limit: int,
) -> dict:
    query = (
        select(Incident, Monitor.name)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(Monitor.organization_id.in_(user_organization_ids(db, user.id, organization_id)))
    )
    if monitor_id:
        query = query.where(Incident.monitor_id == monitor_id)
    if status:
        query = query.where(Incident.status == status)
    if cursor:
        time, row_id = decode_cursor(cursor)
        query = query.where(
            tuple_(Incident.started_at, Incident.id) < tuple_(time, uuid.UUID(row_id))
        )
    # Ask for one extra row to learn whether there is another page.
    rows = db.execute(
        query.order_by(Incident.started_at.desc(), Incident.id.desc()).limit(limit + 1)
    ).all()
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1][0]
        next_cursor = encode_cursor(last.started_at, last.id)
    return {"items": [_summary(i, name) for i, name in page], "next_cursor": next_cursor}


def get_incident(db: Session, user: User, incident_id: uuid.UUID) -> dict:
    row = db.execute(
        select(Incident, Monitor.name)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(
            Incident.id == incident_id,
            Monitor.organization_id.in_(user_organization_ids(db, user.id)),
        )
    ).first()
    if row is None:
        raise NotFound("Incident not found")
    incident, monitor_name = row

    alert_rows = db.execute(
        select(AlertEvent, NotificationChannel.destination)
        .join(NotificationChannel, NotificationChannel.id == AlertEvent.channel_id)
        .where(AlertEvent.incident_id == incident.id)
        .order_by(AlertEvent.created_at)
    )
    check_query = select(MonitorCheck).where(
        MonitorCheck.monitor_id == incident.monitor_id,
        MonitorCheck.checked_at >= incident.started_at,
    )
    if incident.resolved_at:
        check_query = check_query.where(MonitorCheck.checked_at <= incident.resolved_at)
    checks = db.scalars(check_query.order_by(MonitorCheck.checked_at).limit(100))

    return {
        **_summary(incident, monitor_name),
        "alerts": [
            {
                "event_type": a.event_type,
                "destination": destination,
                "delivery_status": a.delivery_status,
                "attempt_count": a.attempt_count,
                "sent_at": a.sent_at,
            }
            for a, destination in alert_rows
        ],
        "checks": list(checks),
    }
