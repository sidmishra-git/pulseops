import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.deps import DB, Auth
from app.modules.incidents import schemas, service

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("", response_model=schemas.IncidentPage)
def list_incidents(
    db: DB,
    auth: Auth,
    organization_id: uuid.UUID | None = None,
    monitor_id: uuid.UUID | None = None,
    status: Literal["open", "resolved", "closed"] | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    return service.list_incidents(
        db,
        auth.user,
        organization_id=organization_id,
        monitor_id=monitor_id,
        status=status,
        cursor=cursor,
        limit=limit,
    )


@router.get("/{incident_id}", response_model=schemas.IncidentDetail)
def get_incident(incident_id: uuid.UUID, db: DB, auth: Auth):
    return service.get_incident(db, auth.user, incident_id)
