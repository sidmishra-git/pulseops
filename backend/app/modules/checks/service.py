"""What a worker does for one check. This is the heart of the system.

It is written so that running it twice with the same arguments changes nothing the
second time. A queue can deliver a job more than once, so it has to be that way.
"""

import uuid
from datetime import datetime

from sqlalchemy import select

from app.core import telemetry
from app.database import SessionLocal
from app.models import Monitor, utcnow
from app.modules.checks import repository as repo
from app.modules.checks.http_check import run_check
from app.modules.incidents import service as incidents


def execute_check(
    monitor_id: uuid.UUID, scheduled_for: datetime, *, manual: bool = False
) -> list[uuid.UUID]:
    """Check one monitor and save the result. Returns ids of alerts that need sending."""

    # Step 1: read what to do, then close the transaction.
    with SessionLocal() as db:
        monitor = db.get(Monitor, monitor_id)
        if monitor is None or monitor.archived_at or not (monitor.enabled or manual):
            return []
        if repo.check_exists(db, monitor_id, scheduled_for):
            return []  # already done (the job was delivered twice)
        url, method = monitor.url, monitor.method
        expected, timeout = monitor.expected_status, monitor.timeout_sec

    if not manual:
        telemetry.queue_delay.record(max((utcnow() - scheduled_for).total_seconds(), 0))

    # Step 2: the slow part, with no database transaction or lock held.
    result = run_check(url, method, expected, timeout)
    checked_at = utcnow()

    # Step 3: save everything in one transaction, or nothing at all.
    with SessionLocal() as db:
        # FOR UPDATE: a second worker handling this monitor waits here until we commit.
        monitor = db.scalar(select(Monitor).where(Monitor.id == monitor_id).with_for_update())
        if monitor is None or monitor.archived_at:
            return []
        inserted = repo.insert_if_new(
            db,
            monitor_id=monitor_id,
            scheduled_for=scheduled_for,
            checked_at=checked_at,
            status="success" if result.ok else "failure",
            status_code=result.status_code,
            latency_ms=result.latency_ms,
            error_type=result.error_type,
            is_manual=manual,
        )
        if not inserted:
            return []

        monitor.last_checked_at = checked_at
        monitor.last_latency_ms = result.latency_ms

        alert_ids: list[uuid.UUID] = []
        # Manual "check now" results are saved but do not open or close incidents.
        # A late result from an older slot must not move the state backwards.
        newest = monitor.last_state_slot is None or scheduled_for > monitor.last_state_slot
        if not manual and monitor.enabled and newest:
            monitor.last_state_slot = scheduled_for
            alert_ids = incidents.apply_result(db, monitor, result.ok, checked_at)
        db.commit()

    telemetry.checks_total.add(1, {"result": "success" if result.ok else "failure"})
    if result.latency_ms is not None:
        telemetry.check_duration.record(result.latency_ms)
    return alert_ids
