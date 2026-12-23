"""Workspaces and their members."""

import re
import secrets
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core import ratelimit
from app.core.errors import BadRequest, Conflict, Forbidden, NotFound
from app.models import AuditLog, Membership, NotificationChannel, Organization, User
from app.modules.audit import service as audit
from app.modules.auth import repository as auth_repo
from app.modules.organizations.permissions import MANAGERS, require_role

MAX_ORGANIZATIONS_PER_USER = 5


def create(db: Session, user: User, name: str) -> dict:
    owned = db.scalar(
        select(func.count()).select_from(Membership).where(Membership.user_id == user.id)
    )
    if (owned or 0) >= MAX_ORGANIZATIONS_PER_USER:
        raise BadRequest(f"You can belong to at most {MAX_ORGANIZATIONS_PER_USER} workspaces")

    organization = Organization(name=name, slug=_unique_slug(db, name))
    db.add(organization)
    db.flush()
    db.add(Membership(organization_id=organization.id, user_id=user.id, role="owner"))
    # Alerts go to the creator by default. Sending starts once the email is verified.
    db.add(
        NotificationChannel(
            organization_id=organization.id, destination=user.email, verified=user.is_verified
        )
    )
    audit.record(
        db,
        "organization.created",
        actor_id=user.id,
        organization_id=organization.id,
        subject_id=organization.id,
    )
    db.commit()
    return _as_response(organization, "owner")


def _unique_slug(db: Session, name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:100] or "workspace"
    slug = base
    while db.scalar(select(Organization.id).where(Organization.slug == slug)):
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug


def _as_response(organization: Organization, role: str) -> dict:
    return {
        "id": organization.id,
        "name": organization.name,
        "slug": organization.slug,
        "role": role,
    }


def list_for_user(db: Session, user: User) -> list[dict]:
    memberships = db.scalars(
        select(Membership)
        .options(joinedload(Membership.organization))
        .where(Membership.user_id == user.id)
        .order_by(Membership.created_at)
    )
    return [_as_response(m.organization, m.role) for m in memberships]


def list_members(db: Session, user: User, organization_id: uuid.UUID) -> list[dict]:
    require_role(db, user.id, organization_id)
    memberships = db.scalars(
        select(Membership)
        .options(joinedload(Membership.user))
        .where(Membership.organization_id == organization_id)
        .order_by(Membership.created_at)
    )
    return [_member(m.user, m.role) for m in memberships]


def _member(user: User, role: str) -> dict:
    return {"user_id": user.id, "email": user.email, "name": user.name, "role": role}


def add_member(
    db: Session, actor: User, organization_id: uuid.UUID, email: str, role: str
) -> dict:
    actor_role = require_role(db, actor.id, organization_id, *MANAGERS)
    if role == "owner" and actor_role != "owner":
        raise Forbidden("Only an owner can add another owner")
    # Stops an admin from probing many addresses to learn who has an account.
    ratelimit.limit(f"add-member:{organization_id}", 20, 3600)
    user = auth_repo.get_user_by_email(db, email.lower())
    if user is None:
        raise NotFound("No account with that email. Ask them to register first.")
    if db.get(Membership, (organization_id, user.id)):
        raise Conflict("That person is already a member")
    db.add(Membership(organization_id=organization_id, user_id=user.id, role=role))
    audit.record(
        db,
        f"member.added:{role}",
        actor_id=actor.id,
        organization_id=organization_id,
        subject_id=user.id,
    )
    db.commit()
    return _member(user, role)


def change_role(
    db: Session, actor: User, organization_id: uuid.UUID, user_id: uuid.UUID, role: str
) -> dict:
    actor_role = require_role(db, actor.id, organization_id, *MANAGERS)
    membership = _get_membership(db, organization_id, user_id)
    if "owner" in (role, membership.role) and actor_role != "owner":
        raise Forbidden("Only an owner can change owners")
    if membership.role == "owner" and role != "owner":
        _keep_one_owner(db, organization_id)
    membership.role = role
    audit.record(
        db,
        f"member.role_changed:{role}",
        actor_id=actor.id,
        organization_id=organization_id,
        subject_id=user_id,
    )
    db.commit()
    return _member(db.get_one(User, user_id), role)


def remove_member(
    db: Session, actor: User, organization_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    # Anyone may leave. Removing someone else needs a manager.
    allowed = () if user_id == actor.id else MANAGERS
    actor_role = require_role(db, actor.id, organization_id, *allowed)
    membership = _get_membership(db, organization_id, user_id)
    if membership.role == "owner":
        if actor_role != "owner":
            raise Forbidden("Only an owner can remove an owner")
        _keep_one_owner(db, organization_id)
    db.delete(membership)
    audit.record(
        db,
        "member.removed",
        actor_id=actor.id,
        organization_id=organization_id,
        subject_id=user_id,
    )
    db.commit()


def _get_membership(db: Session, organization_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    membership = db.get(Membership, (organization_id, user_id))
    if membership is None:
        raise NotFound("Member not found")
    return membership


def _keep_one_owner(db: Session, organization_id: uuid.UUID) -> None:
    # Lock the owner rows so two owners cannot demote each other at the same moment.
    owners = db.scalars(
        select(Membership.user_id)
        .where(Membership.organization_id == organization_id, Membership.role == "owner")
        .with_for_update()
    ).all()
    if len(owners) <= 1:
        raise BadRequest("A workspace needs at least one owner")


def audit_history(db: Session, user: User, organization_id: uuid.UUID) -> list[dict]:
    require_role(db, user.id, organization_id, *MANAGERS)
    rows = db.execute(
        select(AuditLog, User.name)
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.organization_id == organization_id)
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    )
    return [
        {
            "id": log.id,
            "action": log.action,
            "actor_name": actor_name,
            "subject_id": log.subject_id,
            "created_at": log.created_at,
        }
        for log, actor_name in rows
    ]
