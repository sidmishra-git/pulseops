"""Endpoints for the people and machines that operate the system."""

import logging
import time

from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select, text

from app.config import get_settings
from app.core.errors import NotFound, Unauthorized
from app.core.redis_client import get_redis
from app.core.security import constant_time_equals
from app.database import SessionLocal
from app.models import AlertEvent, Incident, Monitor, utcnow

router = APIRouter(tags=["system"])
logger = logging.getLogger(__name__)

SCHEDULER_HEARTBEAT = "pulseops:heartbeat:scheduler"
WORKER_HEARTBEAT = "pulseops:heartbeat:worker"
QUEUE_NAME = "celery"  # Celery's default queue is a Redis list with this name


@router.get("/health")
def health():
    """Liveness: is the process running? Deliberately checks nothing else."""
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response):
    """Readiness: can we actually serve requests? Checks the database and Redis."""
    checks = {"database": _database_ok(), "redis": _redis_ok()}
    healthy = all(checks.values())
    if not healthy:
        response.status_code = 503
    return {"status": "ready" if healthy else "not ready", "checks": checks}


def _database_ok() -> bool:
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("database is not reachable")
        return False


def _redis_ok() -> bool:
    try:
        return bool(get_redis().ping())
    except Exception:
        logger.exception("redis is not reachable")
        return False


@router.get("/metrics")
def metrics(request: Request):
    """Numbers in the Prometheus text format."""
    settings = get_settings()
    if settings.metrics_token:
        sent = request.headers.get("Authorization", "")
        if not constant_time_equals(sent, f"Bearer {settings.metrics_token}"):
            raise Unauthorized("A metrics token is required")
    elif settings.is_production:
        raise NotFound("Set METRICS_TOKEN to enable this page")
    body = "".join(f"pulseops_{name} {value}\n" for name, value in collect_metrics().items())
    return Response(body, media_type="text/plain")


def collect_metrics() -> dict[str, float]:
    now = utcnow()
    redis = get_redis()
    with SessionLocal() as db:
        oldest_due = db.scalar(
            select(func.min(Monitor.next_run_at)).where(
                Monitor.enabled, Monitor.archived_at.is_(None)
            )
        )
        values: dict[str, float] = {
            # How late is the most overdue check? Grows if the scheduler is stuck.
            "schedule_lag_seconds": max((now - oldest_due).total_seconds(), 0) if oldest_due else 0,
            "open_incidents": db.scalar(
                select(func.count()).select_from(Incident).where(Incident.status == "open")
            )
            or 0,
            "alerts_pending": db.scalar(
                select(func.count())
                .select_from(AlertEvent)
                .where(AlertEvent.delivery_status.in_(("pending", "sending")))
            )
            or 0,
            "alerts_failed": db.scalar(
                select(func.count())
                .select_from(AlertEvent)
                .where(AlertEvent.delivery_status == "failed")
            )
            or 0,
        }
    # Grows if workers cannot keep up with the scheduler.
    values["queue_depth"] = redis.llen(QUEUE_NAME)
    for name, key in (("scheduler", SCHEDULER_HEARTBEAT), ("worker", WORKER_HEARTBEAT)):
        last = redis.get(key)
        age = round(time.time() - float(last), 1) if last else -1
        values[f"{name}_heartbeat_age_seconds"] = age
    return values
