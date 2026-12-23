import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.auth.schemas import Name

Url = Annotated[str, Field(min_length=8, max_length=2048)]
Method = Literal["GET", "HEAD"]  # no POST: a monitor must never change data on the target
Interval = Annotated[int, Field(ge=1, le=3600)]  # the real minimum comes from settings
Timeout = Annotated[int, Field(ge=1, le=30)]
StatusCode = Annotated[int, Field(ge=100, le=599)]


class MonitorCreate(BaseModel):
    organization_id: uuid.UUID
    name: Name
    url: Url
    method: Method = "GET"
    interval_sec: Interval = 60
    timeout_sec: Timeout = 10
    expected_status: StatusCode = 200


class MonitorUpdate(BaseModel):
    """PATCH: only the fields you send are changed."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    url: Url | None = None
    method: Method | None = None
    interval_sec: Interval | None = None
    timeout_sec: Timeout | None = None
    expected_status: StatusCode | None = None
    enabled: bool | None = None


class MonitorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    url: str
    method: str
    interval_sec: int
    timeout_sec: int
    expected_status: int
    enabled: bool
    state: str
    last_checked_at: datetime | None
    last_latency_ms: int | None
    created_at: datetime


class MonitorPage(BaseModel):
    items: list[MonitorResponse]
    next_cursor: str | None
