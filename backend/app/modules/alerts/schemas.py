import uuid

from pydantic import BaseModel, ConfigDict, EmailStr


class ChannelCreate(BaseModel):
    organization_id: uuid.UUID
    destination: EmailStr


class ChannelResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    type: str
    destination: str
    verified: bool
