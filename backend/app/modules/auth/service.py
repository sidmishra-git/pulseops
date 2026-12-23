"""Registration, login sessions, email verification and password reset."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import ratelimit, security
from app.core.errors import BadRequest, Conflict, Unauthorized
from app.models import NotificationChannel, User, UserSession, utcnow
from app.modules.audit import service as audit
from app.modules.auth import repository as repo
from app.worker import queue

RESET_REQUESTED = "If an account exists for that email, we have sent a password reset link."


@dataclass
class NewSession:
    """The two cookie values. They exist only long enough to be sent to the browser."""

    token: str
    csrf_token: str


def register(db: Session, email: str, name: str, password: str, client_ip: str) -> User:
    ratelimit.limit(f"register:ip:{client_ip}", 10, 3600)
    email = email.lower()
    if repo.get_user_by_email(db, email):
        raise Conflict("An account with this email already exists")
    user = User(email=email, name=name, password_hash=security.hash_password(password))
    db.add(user)
    try:
        db.flush()  # send the INSERT now so the user gets an id
    except IntegrityError as exc:  # two sign-ups with the same email at the same moment
        db.rollback()
        raise Conflict("An account with this email already exists") from exc
    audit.record(db, "user.registered", actor_id=user.id, subject_id=user.id)
    token = _issue_verification_token(db, user)
    db.commit()
    _send_verification_email(user, token)
    return user


def login(db: Session, email: str, password: str, client_ip: str) -> tuple[User, NewSession]:
    email = email.lower()
    ratelimit.limit(f"login:ip:{client_ip}", 30, 300)
    ratelimit.limit(f"login:email:{email}", 10, 300)
    user = repo.get_user_by_email(db, email)
    # verify_password runs even for unknown emails, so timing does not reveal who exists.
    if not security.verify_password(password, user.password_hash if user else None):
        raise Unauthorized("Wrong email or password")
    assert user is not None
    session = _start_session(db, user)
    db.commit()
    return user, session


def _start_session(db: Session, user: User, absolute_expires_at=None) -> NewSession:
    settings = get_settings()
    now = utcnow()
    absolute = absolute_expires_at or now + timedelta(days=settings.session_max_days)
    new = NewSession(token=security.new_token(), csrf_token=security.new_token())
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=security.hash_token(new.token),
            csrf_token=new.csrf_token,
            expires_at=min(now + timedelta(hours=settings.session_ttl_hours), absolute),
            absolute_expires_at=absolute,
        )
    )
    return new


def refresh(db: Session, current: UserSession) -> NewSession:
    """Rotation: the old cookie stops working and a new one replaces it."""
    revoked = db.scalar(
        update(UserSession)
        .where(UserSession.id == current.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
        .returning(UserSession.id)
    )
    if revoked is None:  # another request refreshed it first
        raise Unauthorized("Please log in again")
    session = _start_session(db, current.user, current.absolute_expires_at)
    db.commit()
    return session


def logout(db: Session, current: UserSession) -> None:
    current.revoked_at = utcnow()
    db.commit()


def forgot_password(db: Session, email: str, client_ip: str) -> str:
    """Always returns the same message, so nobody can find out which emails have accounts."""
    email = email.lower()
    ratelimit.limit(f"forgot:ip:{client_ip}", 10, 3600)
    ratelimit.limit(f"forgot:email:{email}", 3, 3600)
    user = repo.get_user_by_email(db, email)
    if user:
        settings = get_settings()
        token = security.new_token()
        repo.cancel_tokens(db, user.id, "password_reset")
        repo.add_token(
            db,
            "password_reset",
            security.hash_token(token),
            utcnow() + timedelta(minutes=settings.password_reset_ttl_minutes),
            user_id=user.id,
        )
        audit.record(db, "user.password_reset_requested", actor_id=user.id, subject_id=user.id)
        db.commit()
        # The part after # is never sent to a server, so it stays out of access logs.
        queue.publish_email(
            user.email,
            "Reset your PulseOps password",
            f"Hello {user.name},\n\nUse this link to choose a new password:\n"
            f"{settings.base_url}/reset-password#token={token}\n\n"
            f"It works once and expires in {settings.password_reset_ttl_minutes} minutes. "
            "If you did not ask for this, ignore this email.",
        )
    return RESET_REQUESTED


def reset_password(db: Session, token: str, new_password: str) -> None:
    used = repo.consume_token(db, "password_reset", security.hash_token(token))
    if used is None or used.user_id is None:
        raise BadRequest("This reset link is invalid, already used, or expired")
    user = db.get_one(User, used.user_id)
    user.password_hash = security.hash_password(new_password)
    repo.revoke_all_sessions(db, user.id)  # log out everywhere, including any attacker
    audit.record(db, "user.password_reset", actor_id=user.id, subject_id=user.id)
    db.commit()  # token, password, sessions and audit entry change together


def verify_email(db: Session, token: str) -> None:
    used = repo.consume_token(db, "verify_email", security.hash_token(token))
    if used is None or used.user_id is None:
        raise BadRequest("This verification link is invalid, already used, or expired")
    user = db.get_one(User, used.user_id)
    user.is_verified = True
    # Alert addresses equal to this email are now proven to belong to this person.
    db.execute(
        update(NotificationChannel)
        .where(
            func.lower(NotificationChannel.destination) == user.email,
            NotificationChannel.organization_id.in_(_own_organization_ids(user)),
        )
        .values(verified=True)
    )
    audit.record(db, "user.email_verified", actor_id=user.id, subject_id=user.id)
    db.commit()


def _own_organization_ids(user: User):
    from app.models import Membership

    return select(Membership.organization_id).where(Membership.user_id == user.id)


def resend_verification(db: Session, user: User) -> None:
    if user.is_verified:
        return
    ratelimit.limit(f"verify:user:{user.id}", 3, 3600)
    token = _issue_verification_token(db, user)
    db.commit()
    _send_verification_email(user, token)


def _issue_verification_token(db: Session, user: User) -> str:
    token = security.new_token()
    repo.cancel_tokens(db, user.id, "verify_email")
    repo.add_token(
        db,
        "verify_email",
        security.hash_token(token),
        utcnow() + timedelta(hours=get_settings().verification_ttl_hours),
        user_id=user.id,
    )
    return token


def _send_verification_email(user: User, token: str) -> None:
    queue.publish_email(
        user.email,
        "Verify your PulseOps email",
        f"Hello {user.name},\n\nConfirm your email address so PulseOps can send you alerts:\n"
        f"{get_settings().base_url}/verify-email#token={token}\n",
    )
