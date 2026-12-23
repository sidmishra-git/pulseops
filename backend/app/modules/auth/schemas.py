"""The exact shape of request and response bodies. FastAPI validates these for us."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Password = Annotated[str, Field(min_length=8, max_length=128)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class RegisterRequest(BaseModel):
    email: EmailStr
    name: Name
    password: Password


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=128)]


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: Annotated[str, Field(min_length=10, max_length=200)]
    password: Password


class TokenRequest(BaseModel):
    token: Annotated[str, Field(min_length=10, max_length=200)]


class MessageResponse(BaseModel):
    message: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str
    is_verified: bool
    created_at: datetime


class MembershipResponse(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: str


class MeResponse(UserResponse):
    memberships: list[MembershipResponse]
    session_expires_at: datetime
