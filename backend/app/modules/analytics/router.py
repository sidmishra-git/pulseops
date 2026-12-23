import uuid
from typing import Literal

from fastapi import APIRouter

from app.deps import DB, Auth
from app.modules.analytics import schemas, service

router = APIRouter(tags=["analytics"])

Window = Literal["24h", "7d", "30d"]


@router.get("/analytics/overview", response_model=schemas.Overview)
def overview(db: DB, auth: Auth, window: Window = "24h", organization_id: uuid.UUID | None = None):
    return service.overview(db, auth.user, window, organization_id)


@router.get("/monitors/{monitor_id}/analytics", response_model=schemas.Stats)
def monitor_analytics(monitor_id: uuid.UUID, db: DB, auth: Auth, window: Window = "24h"):
    return service.monitor_stats(db, auth.user, monitor_id, window)
