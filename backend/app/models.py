"""All database tables, in one file so you can read the whole data model at once.

Each class is a table and each attribute is a column. After changing this file,
create a migration (see docs/STUDY_NOTES.md, "How to add a feature").
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    # Predictable constraint names make migrations easier to write and read.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True), uuid.UUID: Uuid}


def id_column() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = id_column()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Organization(Base):
    """A workspace. Every monitor belongs to exactly one organization."""

    __tablename__ = "organizations"

    id: Mapped[uuid.UUID] = id_column()
    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Membership(Base):
    """Which user belongs to which organization, and with what role."""

    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'admin', 'viewer')", name="role"),
        Index("ix_memberships_user_id", "user_id"),
    )

    # The two columns together are the primary key, so a user appears once per organization.
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    user: Mapped[User] = relationship()
    organization: Mapped[Organization] = relationship()


class UserSession(Base):
    """A logged-in browser. Only a hash of the cookie value is stored."""

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = id_column()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    absolute_expires_at: Mapped[datetime]  # refreshing can never go past this
    revoked_at: Mapped[datetime | None]

    user: Mapped[User] = relationship()


class AuthToken(Base):
    """Single-use links sent by email: password reset and email verification."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('password_reset', 'verify_email', 'verify_channel')", name="purpose"
        ),
    )

    id: Mapped[uuid.UUID] = id_column()
    purpose: Mapped[str] = mapped_column(String(30))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    channel_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("notification_channels.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class Monitor(Base):
    __tablename__ = "monitors"
    __table_args__ = (
        CheckConstraint("method IN ('GET', 'HEAD')", name="method"),
        CheckConstraint("state IN ('healthy', 'degraded', 'down', 'recovering')", name="state"),
        # The scheduler asks "which enabled monitors are due?" every few seconds.
        Index("ix_monitors_enabled_next_run_at", "enabled", "next_run_at"),
        Index("ix_monitors_organization_id_created_at", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = id_column()
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(2048))
    method: Mapped[str] = mapped_column(String(4), default="GET")
    interval_sec: Mapped[int] = mapped_column(default=60)
    timeout_sec: Mapped[int] = mapped_column(default=10)
    expected_status: Mapped[int] = mapped_column(default=200)
    enabled: Mapped[bool] = mapped_column(default=True)
    next_run_at: Mapped[datetime] = mapped_column(default=utcnow)

    # Current position in the incident state machine
    state: Mapped[str] = mapped_column(String(12), default="healthy")
    consecutive_failures: Mapped[int] = mapped_column(default=0)
    consecutive_successes: Mapped[int] = mapped_column(default=0)
    failing_since: Mapped[datetime | None]
    last_state_slot: Mapped[datetime | None]  # newest scheduled check already counted
    last_checked_at: Mapped[datetime | None]
    last_latency_ms: Mapped[int | None]

    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
    archived_at: Mapped[datetime | None]  # "deleted" monitors keep their history


class MonitorCheck(Base):
    """One health check result."""

    __tablename__ = "monitor_checks"
    __table_args__ = (
        # The deduplication key: running the same scheduled check twice stores one row.
        UniqueConstraint("monitor_id", "scheduled_for", name="uq_monitor_checks_slot"),
        CheckConstraint("status IN ('success', 'failure')", name="status"),
        Index("ix_monitor_checks_monitor_id_checked_at", "monitor_id", text("checked_at DESC")),
        Index("ix_monitor_checks_checked_at", "checked_at"),  # used by the cleanup job
    )

    # A number instead of a UUID: this table grows fastest, and numbers index smaller.
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    monitor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    scheduled_for: Mapped[datetime]
    checked_at: Mapped[datetime] = mapped_column(default=utcnow)
    status: Mapped[str] = mapped_column(String(10))
    status_code: Mapped[int | None]
    latency_ms: Mapped[int | None]
    error_type: Mapped[str | None] = mapped_column(String(30))
    is_manual: Mapped[bool] = mapped_column(default=False)


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'resolved', 'closed')", name="status"),
        # The database itself refuses a second open incident for the same monitor.
        Index(
            "uq_incidents_one_open_per_monitor",
            "monitor_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        Index("ix_incidents_monitor_id_started_at", "monitor_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = id_column()
    monitor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitors.id", ondelete="CASCADE"))
    # open = ongoing, resolved = recovered, closed = stopped by pausing or deleting the monitor
    status: Mapped[str] = mapped_column(String(10), default="open")
    started_at: Mapped[datetime]
    resolved_at: Mapped[datetime | None]
    failure_count: Mapped[int] = mapped_column(default=0)
    recovery_count: Mapped[int] = mapped_column(default=0)

    monitor: Mapped[Monitor] = relationship()


class NotificationChannel(Base):
    __tablename__ = "notification_channels"
    __table_args__ = (
        CheckConstraint("type IN ('email')", name="type"),
        Index(
            "uq_notification_channels_active_destination",
            "organization_id",
            "destination",
            unique=True,
            postgresql_where=text("removed_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = id_column()
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    type: Mapped[str] = mapped_column(String(10), default="email")
    destination: Mapped[str] = mapped_column(String(320))
    verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    removed_at: Mapped[datetime | None]


class AlertEvent(Base):
    """One email that must be sent. Written in the same transaction as the incident."""

    __tablename__ = "alert_events"
    __table_args__ = (
        UniqueConstraint("incident_id", "event_type", "channel_id", name="uq_alert_events_once"),
        CheckConstraint("event_type IN ('outage', 'recovery')", name="event_type"),
        CheckConstraint(
            "delivery_status IN ('pending', 'sending', 'sent', 'failed')", name="delivery_status"
        ),
        Index("ix_alert_events_delivery_status_next_attempt_at", "delivery_status",
              "next_attempt_at"),
    )

    id: Mapped[uuid.UUID] = id_column()
    incident_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"))
    channel_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification_channels.id", ondelete="CASCADE")
    )
    event_type: Mapped[str] = mapped_column(String(10))
    delivery_status: Mapped[str] = mapped_column(String(10), default="pending")
    attempt_count: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_error: Mapped[str | None] = mapped_column(String(200))
    sent_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)

    channel: Mapped[NotificationChannel] = relationship()
    incident: Mapped[Incident] = relationship()


class AuditLog(Base):
    """Who changed what, and when."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_organization_id_created_at", "organization_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = id_column()
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(60))
    subject_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
