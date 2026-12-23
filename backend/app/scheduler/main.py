"""The scheduler: a small loop that decides WHAT is due. Workers do the actual work.

Run it with:   python -m app.scheduler.main

Every couple of seconds it claims due monitors and puts one check job per monitor on
the queue. It also re-queues unsent alerts, sends a heartbeat and deletes old data.
"""

import logging
import signal
import threading
import time
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select

from app.config import get_settings
from app.core.logging import setup_logging
from app.core.redis_client import get_redis
from app.core.telemetry import setup_telemetry
from app.database import SessionLocal
from app.models import AuthToken, Monitor, MonitorCheck, UserSession, utcnow
from app.modules.alerts import service as alerts
from app.modules.system.router import SCHEDULER_HEARTBEAT
from app.worker import queue

logger = logging.getLogger("app.scheduler")

TICK_SECONDS = 2
ALERT_SWEEP_SECONDS = 10
HEARTBEAT_TASK_SECONDS = 30
CLEANUP_SECONDS = 3600


def next_slot(previous: datetime, interval_sec: int, now: datetime) -> datetime:
    """Stay on the original rhythm; if we are far behind, skip ahead instead of catching up."""
    following = previous + timedelta(seconds=interval_sec)
    return following if following > now else now + timedelta(seconds=interval_sec)


def claim_and_publish(batch: int = 100) -> int:
    with SessionLocal() as db:
        now = utcnow()
        monitors = db.scalars(
            select(Monitor)
            .where(Monitor.enabled, Monitor.archived_at.is_(None), Monitor.next_run_at <= now)
            .order_by(Monitor.next_run_at)
            .limit(batch)
            # Lock the rows we take. A second scheduler would skip them, not wait.
            .with_for_update(skip_locked=True)
        ).all()
        for monitor in monitors:
            slot = monitor.next_run_at
            # Publish BEFORE commit. If publishing fails, nothing is saved and we try again.
            # If the commit fails, the job may be queued twice: the unique key on
            # (monitor_id, scheduled_for) makes the second run harmless.
            queue.publish_check(monitor.id, slot, expires_in=max(monitor.interval_sec, 60))
            monitor.next_run_at = next_slot(slot, monitor.interval_sec, now)
        db.commit()
        return len(monitors)


def requeue_due_alerts() -> None:
    with SessionLocal() as db:
        alert_ids = alerts.due_alert_ids(db)
    for alert_id in alert_ids:
        queue.publish_alert(alert_id)


def cleanup(batch: int = 5000) -> None:
    """Keeps a small free database from filling up."""
    now = utcnow()
    cutoff = now - timedelta(days=get_settings().check_retention_days)
    while True:  # small batches, so no long lock on a large table
        with SessionLocal() as db:
            old = select(MonitorCheck.id).where(MonitorCheck.checked_at < cutoff).limit(batch)
            statement = delete(MonitorCheck).where(MonitorCheck.id.in_(old))
            deleted = len(db.scalars(statement.returning(MonitorCheck.id)).all())
            db.commit()
        if deleted < batch:
            break
    with SessionLocal() as db:
        db.execute(
            delete(UserSession).where(
                or_(UserSession.expires_at < now, UserSession.revoked_at < now - timedelta(days=1))
            )
        )
        db.execute(delete(AuthToken).where(AuthToken.expires_at < now - timedelta(days=1)))
        db.commit()


def run(stop: threading.Event) -> None:
    jobs = [  # (seconds between runs, function)
        (ALERT_SWEEP_SECONDS, requeue_due_alerts),
        (HEARTBEAT_TASK_SECONDS, queue.publish_heartbeat),
        (CLEANUP_SECONDS, cleanup),
    ]
    last_run = {function: 0.0 for _, function in jobs}
    logger.info("scheduler started")
    while not stop.is_set():
        try:
            if count := claim_and_publish():
                logger.info("checks queued", extra={"count": count})
            for every, function in jobs:
                if time.monotonic() - last_run[function] >= every:
                    function()
                    last_run[function] = time.monotonic()
            get_redis().set(SCHEDULER_HEARTBEAT, time.time(), ex=3600)
            stop.wait(TICK_SECONDS)
        except Exception:
            # A database or Redis outage must not kill the scheduler.
            logger.exception("scheduler loop failed, retrying")
            stop.wait(5)
    logger.info("scheduler stopped")


def main() -> None:
    setup_logging("pulseops-scheduler")
    setup_telemetry("pulseops-scheduler")
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    run(stop)


if __name__ == "__main__":
    main()
