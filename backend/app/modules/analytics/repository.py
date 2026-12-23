"""Aggregation queries. The database does the maths; the browser gets a few hundred
numbers instead of hundreds of thousands of raw rows.

Uptime here is CHECK-BASED: successful scheduled checks / all scheduled checks.
It is not the same as "percentage of time the site was up".
"""

from datetime import datetime

from sqlalchemy import ColumnElement, case, func, literal_column, select
from sqlalchemy.orm import Session

from app.models import Incident, Monitor, MonitorCheck

_successful_latency = case((MonitorCheck.status == "success", MonitorCheck.latency_ms))
_success_count = func.count().filter(MonitorCheck.status == "success")


def _scope(since: datetime, monitor_filter: ColumnElement[bool]) -> list:
    return [
        monitor_filter,
        Monitor.archived_at.is_(None),
        MonitorCheck.checked_at >= since,
        MonitorCheck.is_manual.is_(False),
    ]


def totals(db: Session, since: datetime, monitor_filter: ColumnElement[bool]):
    query = (
        select(
            func.count().label("total"),
            _success_count.label("successful"),
            func.avg(_successful_latency).label("avg_latency"),
            # p95: 95% of successful checks were at least this fast
            func.percentile_cont(0.95).within_group(_successful_latency).label("p95_latency"),
        )
        .select_from(MonitorCheck)
        .join(Monitor, Monitor.id == MonitorCheck.monitor_id)
        .where(*_scope(since, monitor_filter))
    )
    return db.execute(query).one()


def series(db: Session, since: datetime, bucket: str, monitor_filter: ColumnElement[bool]):
    """One row per time bucket, for the charts. `bucket` comes from our own fixed list."""
    bucket_start = func.date_bin(
        literal_column(f"INTERVAL '{bucket}'"),
        MonitorCheck.checked_at,
        literal_column("TIMESTAMPTZ '2000-01-01 00:00:00+00'"),
    )
    query = (
        select(
            bucket_start.label("time"),
            func.count().label("total"),
            _success_count.label("successful"),
            func.avg(_successful_latency).label("avg_latency"),
        )
        .select_from(MonitorCheck)
        .join(Monitor, Monitor.id == MonitorCheck.monitor_id)
        .where(*_scope(since, monitor_filter))
        .group_by(bucket_start)
        .order_by(bucket_start)
    )
    return db.execute(query).all()


def recovery_stats(db: Session, since: datetime, monitor_filter: ColumnElement[bool]):
    """MTTR (mean time to recovery) over incidents resolved in the window."""
    query = (
        select(
            func.count().label("resolved"),
            func.avg(func.extract("epoch", Incident.resolved_at - Incident.started_at)).label(
                "mttr"
            ),
        )
        .select_from(Incident)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(
            monitor_filter,
            Monitor.archived_at.is_(None),
            Incident.status == "resolved",  # "closed" by pausing does not count
            Incident.resolved_at >= since,
        )
    )
    return db.execute(query).one()


def monitor_counts(db: Session, monitor_filter: ColumnElement[bool]):
    query = (
        select(Monitor.state, Monitor.enabled, func.count())
        .where(monitor_filter, Monitor.archived_at.is_(None))
        .group_by(Monitor.state, Monitor.enabled)
    )
    return db.execute(query).all()


def open_incident_count(db: Session, monitor_filter: ColumnElement[bool]) -> int:
    query = (
        select(func.count())
        .select_from(Incident)
        .join(Monitor, Monitor.id == Incident.monitor_id)
        .where(monitor_filter, Incident.status == "open")
    )
    return db.scalar(query) or 0
