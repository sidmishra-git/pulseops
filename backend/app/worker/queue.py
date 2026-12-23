"""The only place that puts background jobs on the queue.

Services call these functions and do not need to know about Celery. Tests replace
them, so no real queue is needed there.
"""

import logging
import uuid
from datetime import datetime

logger = logging.getLogger(__name__)


def publish_check(
    monitor_id: uuid.UUID,
    scheduled_for: datetime,
    *,
    manual: bool = False,
    expires_in: int = 300,
) -> None:
    """Raises if the queue cannot be reached, so the scheduler can try again."""
    from app.worker.tasks import check_monitor

    check_monitor.apply_async(
        args=[str(monitor_id), scheduled_for.isoformat(), manual],
        expires=expires_in,  # a check that waited this long is no longer useful
    )


def publish_alert(alert_id: uuid.UUID) -> None:
    """Safe to fail: the scheduler picks up unsent alerts from the database later."""
    from app.worker.tasks import deliver_alert_task

    try:
        deliver_alert_task.delay(str(alert_id))
    except Exception:
        logger.exception("could not queue alert", extra={"alert_id": str(alert_id)})


def publish_email(to: str, subject: str, body: str) -> None:
    """Queue an account email. A queue problem must not change the API response."""
    from app.worker.tasks import send_email_task

    try:
        send_email_task.delay(to, subject, body)
    except Exception:
        logger.exception("could not queue email", extra={"subject": subject})


def publish_heartbeat() -> None:
    from app.worker.tasks import worker_heartbeat

    worker_heartbeat.apply_async(expires=60)
