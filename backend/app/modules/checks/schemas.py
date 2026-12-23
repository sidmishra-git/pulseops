from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CheckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    checked_at: datetime
    status: str
    status_code: int | None
    latency_ms: int | None
    error_type: str | None
    is_manual: bool


class CheckPage(BaseModel):
    items: list[CheckResponse]
    next_cursor: str | None
