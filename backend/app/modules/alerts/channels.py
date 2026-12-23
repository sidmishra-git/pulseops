"""Managing the email addresses that receive alerts.

A new address must click a confirmation link first. Without that, anyone could make
PulseOps send repeated emails to a stranger.
"""

import uuid
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import ratelimit, security
from app.core.errors import BadRequest, Conflict, NotFound
from app.models import NotificationChannel, Organization, User, utcnow
from app.modules.audit import service as audit
from app.modules.auth import repository as auth_repo
from app.modules.organizations.permissions import MANAGERS, require_role
from app.worker import queue

MAX_CHANNELS = 5


def _active(organization_id: uuid.UUID):
    return select(NotificationChannel).where(
        NotificationChannel.organization_id == organization_id,
        NotificationChannel.removed_at.is_(None),
    )


def list_channels(db: Session, user: User, organization_id: uuid.UUID) -> list[NotificationChannel]:
    require_role(db, user.id, organization_id)
    return list(db.scalars(_active(organization_id).order_by(NotificationChannel.created_at)))


def add_channel(
    db: Session, user: User, organization_id: uuid.UUID, destination: str
) -> NotificationChannel:
    require_role(db, user.id, organization_id, *MANAGERS)
    ratelimit.limit(f"add-channel:{organization_id}", 10, 3600)
    destination = destination.lower()
    existing = db.scalars(_active(organization_id)).all()
    if any(c.destination == destination for c in existing):
        raise Conflict("That address is already added")
    if len(existing) >= MAX_CHANNELS:
        raise BadRequest(f"At most {MAX_CHANNELS} alert addresses per workspace")

    own_verified = user.is_verified and destination == user.email
    channel = NotificationChannel(
        organization_id=organization_id, destination=destination, verified=own_verified
    )
    db.add(channel)
    db.flush()
    token = None
    if not own_verified:
        token = security.new_token()
        auth_repo.add_token(
            db,
            "verify_channel",
            security.hash_token(token),
            utcnow() + timedelta(hours=get_settings().verification_ttl_hours),
            channel_id=channel.id,
        )
    audit.record(
        db,
        "channel.added",
        actor_id=user.id,
        organization_id=organization_id,
        subject_id=channel.id,
    )
    db.commit()

    if token:
        workspace = db.scalar(
            select(func.coalesce(Organization.name, "")).where(Organization.id == organization_id)
        )
        queue.publish_email(
            destination,
            "Confirm PulseOps alert emails",
            f'Someone added this address to receive alerts for the workspace "{workspace}".\n\n'
            f"To accept, open:\n{get_settings().base_url}/verify-channel#token={token}\n\n"
            "If you did not expect this, ignore this email and nothing will be sent.",
        )
    return channel


def remove_channel(db: Session, user: User, channel_id: uuid.UUID) -> None:
    channel = db.get(NotificationChannel, channel_id)
    if channel is None or channel.removed_at:
        raise NotFound("Alert address not found")
    require_role(db, user.id, channel.organization_id, *MANAGERS)
    channel.removed_at = utcnow()  # kept, so old alert history still makes sense
    audit.record(
        db,
        "channel.removed",
        actor_id=user.id,
        organization_id=channel.organization_id,
        subject_id=channel.id,
    )
    db.commit()


def verify_channel(db: Session, token: str) -> None:
    used = auth_repo.consume_token(db, "verify_channel", security.hash_token(token))
    if used is None or used.channel_id is None:
        raise BadRequest("This confirmation link is invalid, already used, or expired")
    db.get_one(NotificationChannel, used.channel_id).verified = True
    db.commit()
