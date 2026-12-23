import uuid
from datetime import datetime

from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import MonitorCheck


def check_exists(db: Session, monitor_id: uuid.UUID, scheduled_for: datetime) -> bool:
    query = select(MonitorCheck.id).where(
        MonitorCheck.monitor_id == monitor_id, MonitorCheck.scheduled_for == scheduled_for
    )
    return db.scalar(query) is not None


def insert_if_new(db: Session, **values: object) -> bool:
    """Insert unless this slot already has a result. Returns False for a duplicate."""
    statement = (
        insert(MonitorCheck)
        .values(**values)
        .on_conflict_do_nothing(constraint="uq_monitor_checks_slot")
        .returning(MonitorCheck.id)
    )
    return db.scalar(statement) is not None


def history(
    db: Session, monitor_id: uuid.UUID, before: tuple[datetime, int] | None, limit: int
) -> list[MonitorCheck]:
    query = select(MonitorCheck).where(MonitorCheck.monitor_id == monitor_id)
    if before:
        query = query.where(tuple_(MonitorCheck.checked_at, MonitorCheck.id) < tuple_(*before))
    query = query.order_by(MonitorCheck.checked_at.desc(), MonitorCheck.id.desc()).limit(limit)
    return list(db.scalars(query))
