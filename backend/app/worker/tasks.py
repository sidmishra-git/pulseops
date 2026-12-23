"""Background jobs. Each task is a thin wrapper around a service function.

Note the retry rules. A website being down is a normal RESULT, not a task failure,
so it is never retried. Retries are only for our own problems, such as the database
being briefly unavailable.
"""

import time
import uuid
from datetime import datetime

from sqlalchemy.exc import OperationalError

from app.core.email import EmailError, send_email
from app.core.redis_client import get_redis
from app.modules.alerts import service as alerts
from app.modules.checks.service import execute_check
from app.modules.system.router import WORKER_HEARTBEAT
from app.worker import queue
from app.worker.celery_app import celery_app


@celery_app.task(
    name="check_monitor",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=3,
)
def check_monitor(monitor_id: str, scheduled_for: str, manual: bool = False) -> None:
    alert_ids = execute_check(
        uuid.UUID(monitor_id), datetime.fromisoformat(scheduled_for), manual=manual
    )
    for alert_id in alert_ids:
        queue.publish_alert(alert_id)


@celery_app.task(name="deliver_alert")
def deliver_alert_task(alert_id: str) -> None:
    # Retries are tracked in the alert_events table, not by Celery.
    alerts.deliver_alert(uuid.UUID(alert_id))


@celery_app.task(name="send_email", autoretry_for=(EmailError,), retry_backoff=30, max_retries=4)
def send_email_task(to: str, subject: str, body: str) -> None:
    send_email(to, subject, body)


@celery_app.task(name="worker_heartbeat")
def worker_heartbeat() -> None:
    # Proves the whole chain works: scheduler -> Redis -> worker.
    get_redis().set(WORKER_HEARTBEAT, time.time(), ex=3600)
