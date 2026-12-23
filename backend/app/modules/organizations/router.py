import uuid

from fastapi import APIRouter

from app.deps import DB, Auth
from app.modules.organizations import schemas, service

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=list[schemas.OrganizationResponse])
def list_organizations(db: DB, auth: Auth):
    return service.list_for_user(db, auth.user)


@router.post("", response_model=schemas.OrganizationResponse, status_code=201)
def create_organization(body: schemas.OrganizationCreate, db: DB, auth: Auth):
    return service.create(db, auth.user, body.name)


@router.get("/{organization_id}/members", response_model=list[schemas.MemberResponse])
def list_members(organization_id: uuid.UUID, db: DB, auth: Auth):
    return service.list_members(db, auth.user, organization_id)


@router.post(
    "/{organization_id}/members", response_model=schemas.MemberResponse, status_code=201
)
def add_member(organization_id: uuid.UUID, body: schemas.MemberAdd, db: DB, auth: Auth):
    return service.add_member(db, auth.user, organization_id, body.email, body.role)


@router.patch("/{organization_id}/members/{user_id}", response_model=schemas.MemberResponse)
def change_role(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    body: schemas.MemberUpdate,
    db: DB,
    auth: Auth,
):
    return service.change_role(db, auth.user, organization_id, user_id, body.role)


@router.delete("/{organization_id}/members/{user_id}", status_code=204)
def remove_member(organization_id: uuid.UUID, user_id: uuid.UUID, db: DB, auth: Auth):
    service.remove_member(db, auth.user, organization_id, user_id)


@router.get("/{organization_id}/audit-logs", response_model=list[schemas.AuditLogResponse])
def audit_logs(organization_id: uuid.UUID, db: DB, auth: Auth):
    return service.audit_history(db, auth.user, organization_id)
