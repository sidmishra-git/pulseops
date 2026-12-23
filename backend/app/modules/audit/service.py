"""Audit history. The caller commits, so the log entry and the change are saved together."""

import uuid

from sqlalchemy.orm import Session

from app.models import AuditLog


def record(
    db: Session,
    action: str,
    *,
    actor_id: uuid.UUID | None,
    organization_id: uuid.UUID | None = None,
    subject_id: object | None = None,
) -> None:
    db.add(
        AuditLog(
            action=action,
            actor_id=actor_id,
            organization_id=organization_id,
            subject_id=None if subject_id is None else str(subject_id),
        )
    )
