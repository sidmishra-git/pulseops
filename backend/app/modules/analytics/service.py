"""Builds the dashboard numbers, with a very short cache for the overview."""

import json
import logging
import uuid
from datetime import timedelta

import redis
from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.core.redis_client import get_redis
from app.models import Monitor, User, utcnow
from app.modules.analytics import repository as repo
from app.modules.monitors import service as monitors
from app.modules.organizations.permissions import user_organization_ids

logger = logging.getLogger(__name__)

# window name -> (how far back, width of one chart bucket)
WINDOWS = {
    "24h": (timedelta(hours=24), "5 minutes"),
    "7d": (timedelta(days=7), "1 hour"),
    "30d": (timedelta(days=30), "6 hours"),
}
CACHE_SECONDS = 10


def _stats(db: Session, window: str, monitor_filter) -> dict:
    length, bucket = WINDOWS[window]
    since = utcnow() - length
    totals = repo.totals(db, since, monitor_filter)
    recovery = repo.recovery_stats(db, since, monitor_filter)
    return {
        "window": window,
        "total_checks": totals.total,
        "uptime_pct": _percent(totals.successful, totals.total),
        "avg_latency_ms": _rounded(totals.avg_latency),
        "p95_latency_ms": _rounded(totals.p95_latency),
        "resolved_incidents": recovery.resolved,
        "mttr_seconds": _rounded(recovery.mttr),
        "series": [
            {
                "time": row.time,
                "checks": row.total,
                "uptime_pct": _percent(row.successful, row.total),
                "avg_latency_ms": _rounded(row.avg_latency),
            }
            for row in repo.series(db, since, bucket, monitor_filter)
        ],
    }


def _percent(part: int, whole: int) -> float | None:
    return round(100 * part / whole, 2) if whole else None


def _rounded(value) -> float | None:
    return None if value is None else round(float(value), 1)


def overview(db: Session, user: User, window: str, organization_id: uuid.UUID | None) -> dict:
    ids = user_organization_ids(db, user.id, organization_id)
    # The key contains only organizations this user may see, checked just above.
    key = f"pulseops:overview:{window}:{','.join(sorted(map(str, ids)))}"
    if cached := _cache_get(key):
        return cached

    monitor_filter = Monitor.organization_id.in_(ids)
    counts = {"total": 0, "healthy": 0, "degraded": 0, "down": 0, "recovering": 0, "paused": 0}
    for state, enabled, count in repo.monitor_counts(db, monitor_filter):
        counts["total"] += count
        counts[state if enabled else "paused"] += count

    result = {
        **_stats(db, window, monitor_filter),
        "monitors": counts,
        "open_incidents": repo.open_incident_count(db, monitor_filter),
    }
    _cache_set(key, result)
    return result


def monitor_stats(db: Session, user: User, monitor_id: uuid.UUID, window: str) -> dict:
    monitor = monitors.get(db, user, monitor_id)  # raises if it is not yours
    return _stats(db, window, Monitor.id == monitor.id)


def _cache_get(key: str) -> dict | None:
    try:
        value = get_redis().get(key)
    except redis.RedisError:
        logger.warning("cache read failed")
        return None
    return json.loads(value) if value else None


def _cache_set(key: str, value: dict) -> None:
    try:
        get_redis().set(key, json.dumps(jsonable_encoder(value)), ex=CACHE_SECONDS)
    except redis.RedisError:
        logger.warning("cache write failed")
