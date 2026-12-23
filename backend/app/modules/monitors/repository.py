"""Database queries for monitors.

Every query is filtered by the organizations the user belongs to. Knowing a monitor's
id is never enough to read it.
"""

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.models import Membership, Monitor


def get_for_user(
    db: Session, user_id: uuid.UUID, monitor_id: uuid.UUID, *, lock: bool = False
) -> tuple[Monitor, str] | None:
    """The monitor and the user's role in its organization, or None."""
    query = (
        select(Monitor, Membership.role)
        .join(Membership, Membership.organization_id == Monitor.organization_id)
        .where(
            Monitor.id == monitor_id,
            Membership.user_id == user_id,
            Monitor.archived_at.is_(None),
        )
    )
    if lock:
        query = query.with_for_update(of=Monitor)
    row = db.execute(query).first()
    return (row[0], row[1]) if row else None


def search(
    db: Session,
    organization_ids: list[uuid.UUID],
    *,
    text: str | None,
    state: str | None,
    before: tuple[datetime, uuid.UUID] | None,
    limit: int,
) -> list[Monitor]:
    query = select(Monitor).where(
        Monitor.organization_id.in_(organization_ids), Monitor.archived_at.is_(None)
    )
    if text:
        query = query.where(
            or_(
                Monitor.name.icontains(text, autoescape=True),
                Monitor.url.icontains(text, autoescape=True),
            )
        )
    if state == "paused":
        query = query.where(Monitor.enabled.is_(False))
    elif state:
        query = query.where(Monitor.state == state, Monitor.enabled)
    if before:
        query = query.where(tuple_(Monitor.created_at, Monitor.id) < tuple_(*before))
    query = query.order_by(Monitor.created_at.desc(), Monitor.id.desc()).limit(limit)
    return list(db.scalars(query))


def count_active(db: Session, organization_id: uuid.UUID) -> int:
    query = select(func.count()).where(
        Monitor.organization_id == organization_id, Monitor.archived_at.is_(None)
    )
    return db.scalar(query) or 0
