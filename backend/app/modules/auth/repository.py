"""Database queries for users, sessions and one-time tokens."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app.models import AuthToken, User, UserSession, utcnow


def get_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email == email))


def get_active_session(db: Session, token_hash: str) -> UserSession | None:
    return db.scalar(
        select(UserSession)
        .options(joinedload(UserSession.user))
        .where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utcnow(),
        )
    )


def revoke_all_sessions(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


def cancel_tokens(db: Session, user_id: uuid.UUID, purpose: str) -> None:
    """Older unused links stop working when a new one is requested."""
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user_id,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
        )
        .values(used_at=utcnow())
    )


def add_token(
    db: Session,
    purpose: str,
    token_hash: str,
    expires_at: datetime,
    *,
    user_id: uuid.UUID | None = None,
    channel_id: uuid.UUID | None = None,
) -> None:
    db.add(
        AuthToken(
            purpose=purpose,
            token_hash=token_hash,
            expires_at=expires_at,
            user_id=user_id,
            channel_id=channel_id,
        )
    )


def consume_token(db: Session, purpose: str, token_hash: str) -> AuthToken | None:
    """Mark a token as used and return it, in ONE statement.

    "Check then update" would let two requests arriving together both succeed.
    Here the database lets only one of them change the row.
    """
    now = utcnow()
    return db.scalar(
        update(AuthToken)
        .where(
            AuthToken.token_hash == token_hash,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(AuthToken)
    )
