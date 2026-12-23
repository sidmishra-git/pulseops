import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr

from app.modules.auth.schemas import Name

Role = Literal["owner", "admin", "viewer"]


class OrganizationCreate(BaseModel):
    name: Name


class OrganizationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    role: str


class MemberAdd(BaseModel):
    email: EmailStr
    role: Role = "viewer"


class MemberUpdate(BaseModel):
    role: Role


class MemberResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str
    role: str


class AuditLogResponse(BaseModel):
    id: uuid.UUID
    action: str
    actor_name: str | None
    subject_id: str | None
    created_at: datetime
