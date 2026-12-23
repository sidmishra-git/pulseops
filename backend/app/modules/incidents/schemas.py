import uuid
from datetime import datetime

from pydantic import BaseModel

from app.modules.checks.schemas import CheckResponse


class IncidentResponse(BaseModel):
    id: uuid.UUID
    monitor_id: uuid.UUID
    monitor_name: str
    status: str
    started_at: datetime
    resolved_at: datetime | None
    failure_count: int
    recovery_count: int


class IncidentPage(BaseModel):
    items: list[IncidentResponse]
    next_cursor: str | None


class AlertResponse(BaseModel):
    event_type: str
    destination: str
    delivery_status: str
    attempt_count: int
    sent_at: datetime | None


class IncidentDetail(IncidentResponse):
    alerts: list[AlertResponse]
    checks: list[CheckResponse]
