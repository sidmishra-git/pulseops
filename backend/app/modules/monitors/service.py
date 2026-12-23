"""Business rules for monitors: who may do what, and what is allowed."""

import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import ratelimit
from app.core.errors import BadRequest, Forbidden, NotFound, ServiceUnavailable
from app.core.pagination import decode_cursor, encode_cursor
from app.models import Monitor, User, utcnow
from app.modules.audit import service as audit
from app.modules.checks import repository as check_repo
from app.modules.checks.url_guard import BlockedDestination, validate_monitor_url
from app.modules.incidents import service as incidents
from app.modules.monitors import repository as repo
from app.modules.monitors.schemas import MonitorCreate, MonitorUpdate
from app.modules.organizations.permissions import (
    MANAGERS,
    require_role,
    user_organization_ids,
)
from app.worker import queue


def _safe_url(url: str) -> str:
    try:
        return validate_monitor_url(url)
    except BlockedDestination as exc:
        raise BadRequest(str(exc)) from exc


def _check_timing(interval_sec: int, timeout_sec: int) -> None:
    minimum = get_settings().min_interval_seconds
    if interval_sec < minimum:
        raise BadRequest(f"The interval must be at least {minimum} seconds")
    if timeout_sec >= interval_sec:
        raise BadRequest("The timeout must be shorter than the interval")


def _get(db: Session, user: User, monitor_id: uuid.UUID, *, write: bool = False) -> Monitor:
    found = repo.get_for_user(db, user.id, monitor_id, lock=write)
    if found is None:
        raise NotFound("Monitor not found")
    monitor, role = found
    if write and role not in MANAGERS:
        raise Forbidden("Viewers cannot change monitors")
    return monitor


def create(db: Session, user: User, data: MonitorCreate) -> Monitor:
    require_role(db, user.id, data.organization_id, *MANAGERS)
    limit = get_settings().max_monitors_per_org
    if repo.count_active(db, data.organization_id) >= limit:
        raise BadRequest(f"A workspace can have at most {limit} monitors")
    _check_timing(data.interval_sec, data.timeout_sec)

    values = data.model_dump()
    values["url"] = _safe_url(data.url)
    monitor = Monitor(**values, next_run_at=utcnow())  # due immediately
    db.add(monitor)
    db.flush()
    audit.record(
        db,
        "monitor.created",
        actor_id=user.id,
        organization_id=monitor.organization_id,
        subject_id=monitor.id,
    )
    db.commit()
    return monitor


def list_monitors(
    db: Session,
    user: User,
    *,
    organization_id: uuid.UUID | None,
    text: str | None,
    state: str | None,
    cursor: str | None,
    limit: int,
) -> dict:
    before = None
    if cursor:
        time, row_id = decode_cursor(cursor)
        before = (time, uuid.UUID(row_id))
    rows = repo.search(
        db,
        user_organization_ids(db, user.id, organization_id),
        text=text,
        state=state,
        before=before,
        limit=limit + 1,  # one extra tells us whether there is a next page
    )
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        next_cursor = encode_cursor(page[-1].created_at, page[-1].id)
    return {"items": page, "next_cursor": next_cursor}


def get(db: Session, user: User, monitor_id: uuid.UUID) -> Monitor:
    return _get(db, user, monitor_id)


def update(db: Session, user: User, monitor_id: uuid.UUID, data: MonitorUpdate) -> Monitor:
    monitor = _get(db, user, monitor_id, write=True)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if not changes:
        return monitor
    _check_timing(
        changes.get("interval_sec", monitor.interval_sec),
        changes.get("timeout_sec", monitor.timeout_sec),
    )
    if "url" in changes:
        changes["url"] = _safe_url(changes["url"])

    was_enabled = monitor.enabled
    for field, value in changes.items():
        setattr(monitor, field, value)

    now = utcnow()
    action = "monitor.updated"
    if was_enabled and not monitor.enabled:
        incidents.reset_monitor(db, monitor, now)
        action = "monitor.paused"
    elif not was_enabled and monitor.enabled:
        monitor.next_run_at = now
        action = "monitor.resumed"
    audit.record(
        db,
        action,
        actor_id=user.id,
        organization_id=monitor.organization_id,
        subject_id=monitor.id,
    )
    db.commit()
    return monitor


def delete(db: Session, user: User, monitor_id: uuid.UUID) -> None:
    """Archive instead of erasing, so incident history survives."""
    monitor = _get(db, user, monitor_id, write=True)
    now = utcnow()
    incidents.reset_monitor(db, monitor, now)
    monitor.enabled = False
    monitor.archived_at = now
    audit.record(
        db,
        "monitor.deleted",
        actor_id=user.id,
        organization_id=monitor.organization_id,
        subject_id=monitor.id,
    )
    db.commit()


def request_check(db: Session, user: User, monitor_id: uuid.UUID) -> None:
    """Queue a "check now". The API never waits for the target website itself."""
    found = repo.get_for_user(db, user.id, monitor_id)
    if found is None:
        raise NotFound("Monitor not found")
    if found[1] not in MANAGERS:
        raise Forbidden("Viewers cannot run checks")
    ratelimit.limit(f"manual-check:{monitor_id}", 6, 60)
    try:
        queue.publish_check(monitor_id, utcnow(), manual=True, expires_in=60)
    except Exception as exc:
        raise ServiceUnavailable("The job queue is unavailable. Try again shortly.") from exc


def check_history(
    db: Session, user: User, monitor_id: uuid.UUID, cursor: str | None, limit: int
) -> dict:
    monitor = _get(db, user, monitor_id)
    before = None
    if cursor:
        time, row_id = decode_cursor(cursor)
        if not row_id.isdigit():
            raise BadRequest("Invalid cursor")
        before = (time, int(row_id))
    rows = check_repo.history(db, monitor.id, before, limit + 1)
    page = rows[:limit]
    next_cursor = None
    if len(rows) > limit:
        next_cursor = encode_cursor(page[-1].checked_at, page[-1].id)
    return {"items": page, "next_cursor": next_cursor}
