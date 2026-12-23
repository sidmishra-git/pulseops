"""Role based access control (RBAC) in one place.

owner   everything, including managing other owners
admin   manage monitors, alert emails and members
viewer  read only
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Forbidden, NotFound
from app.models import Membership

MANAGERS = ("owner", "admin")


def user_organization_ids(
    db: Session, user_id: uuid.UUID, organization_id: uuid.UUID | None = None
) -> list[uuid.UUID]:
    """Every list endpoint filters by these ids. This is what keeps tenants apart."""
    query = select(Membership.organization_id).where(Membership.user_id == user_id)
    if organization_id:
        query = query.where(Membership.organization_id == organization_id)
    ids = list(db.scalars(query))
    if organization_id and not ids:
        raise NotFound("Organization not found")
    return ids


def require_role(
    db: Session, user_id: uuid.UUID, organization_id: uuid.UUID, *roles: str
) -> str:
    """Return the user's role, or fail.

    Outsiders get "not found" rather than "forbidden", so they cannot even confirm
    that the organization exists.
    """
    membership = db.get(Membership, (organization_id, user_id))
    if membership is None:
        raise NotFound("Organization not found")
    if roles and membership.role not in roles:
        raise Forbidden("Your role does not allow this")
    return membership.role
