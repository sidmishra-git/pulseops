"""The /monitors endpoints. Each one just calls the service."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.deps import DB, Auth
from app.modules.auth.schemas import MessageResponse
from app.modules.checks.schemas import CheckPage
from app.modules.monitors import schemas, service

router = APIRouter(prefix="/monitors", tags=["monitors"])

Limit = Annotated[int, Query(ge=1, le=100)]


@router.get("", response_model=schemas.MonitorPage)
def list_monitors(
    db: DB,
    auth: Auth,
    organization_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    state: Literal["healthy", "degraded", "down", "recovering", "paused"] | None = None,
    cursor: str | None = None,
    limit: Limit = 20,
):
    return service.list_monitors(
        db,
        auth.user,
        organization_id=organization_id,
        text=q,
        state=state,
        cursor=cursor,
        limit=limit,
    )


@router.post("", response_model=schemas.MonitorResponse, status_code=201)
def create_monitor(body: schemas.MonitorCreate, db: DB, auth: Auth):
    return service.create(db, auth.user, body)


@router.get("/{monitor_id}", response_model=schemas.MonitorResponse)
def get_monitor(monitor_id: uuid.UUID, db: DB, auth: Auth):
    return service.get(db, auth.user, monitor_id)


@router.patch("/{monitor_id}", response_model=schemas.MonitorResponse)
def update_monitor(monitor_id: uuid.UUID, body: schemas.MonitorUpdate, db: DB, auth: Auth):
    return service.update(db, auth.user, monitor_id, body)


@router.delete("/{monitor_id}", status_code=204)
def delete_monitor(monitor_id: uuid.UUID, db: DB, auth: Auth):
    service.delete(db, auth.user, monitor_id)


@router.post("/{monitor_id}/check", response_model=MessageResponse, status_code=202)
def check_now(monitor_id: uuid.UUID, db: DB, auth: Auth):
    service.request_check(db, auth.user, monitor_id)
    return {"message": "Check queued. The result appears in the history in a few seconds."}


@router.get("/{monitor_id}/checks", response_model=CheckPage)
def check_history(
    monitor_id: uuid.UUID,
    db: DB,
    auth: Auth,
    cursor: str | None = None,
    limit: Limit = 25,
):
    return service.check_history(db, auth.user, monitor_id, cursor, limit)
