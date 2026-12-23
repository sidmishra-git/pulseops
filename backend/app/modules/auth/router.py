"""HTTP endpoints for accounts. They only translate between HTTP and the service."""

from fastapi import APIRouter, Response
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import get_settings
from app.deps import CSRF_COOKIE, DB, SESSION_COOKIE, Auth, ClientIP
from app.models import Membership
from app.modules.auth import schemas, service

router = APIRouter(tags=["auth"])


def _set_cookies(response: Response, session: service.NewSession) -> None:
    settings = get_settings()

    def set_cookie(name: str, value: str, *, httponly: bool) -> None:
        response.set_cookie(
            name,
            value,
            httponly=httponly,
            max_age=settings.session_ttl_hours * 3600,
            path="/",
            samesite="lax",
            secure=settings.is_production,  # HTTPS only in production
        )

    # HttpOnly: JavaScript cannot read the session cookie, so injected scripts cannot steal it.
    set_cookie(SESSION_COOKIE, session.token, httponly=True)
    # The CSRF cookie must be readable so our own frontend can copy it into a header.
    set_cookie(CSRF_COOKIE, session.csrf_token, httponly=False)


def _clear_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.post("/auth/register", response_model=schemas.UserResponse, status_code=201)
def register(body: schemas.RegisterRequest, db: DB, ip: ClientIP):
    return service.register(db, body.email, body.name, body.password, ip)


@router.post("/auth/login", response_model=schemas.UserResponse)
def login(body: schemas.LoginRequest, response: Response, db: DB, ip: ClientIP):
    user, session = service.login(db, body.email, body.password, ip)
    _set_cookies(response, session)
    return user


@router.post("/auth/refresh", status_code=204)
def refresh(response: Response, db: DB, auth: Auth):
    _set_cookies(response, service.refresh(db, auth.session))


@router.post("/auth/logout", status_code=204)
def logout(response: Response, db: DB, auth: Auth):
    service.logout(db, auth.session)
    _clear_cookies(response)


@router.post("/auth/forgot-password", response_model=schemas.MessageResponse)
def forgot_password(body: schemas.ForgotPasswordRequest, db: DB, ip: ClientIP):
    return {"message": service.forgot_password(db, body.email, ip)}


@router.post("/auth/reset-password", response_model=schemas.MessageResponse)
def reset_password(body: schemas.ResetPasswordRequest, db: DB):
    service.reset_password(db, body.token, body.password)
    return {"message": "Password updated. Please log in with your new password."}


@router.post("/auth/verify-email", response_model=schemas.MessageResponse)
def verify_email(body: schemas.TokenRequest, db: DB):
    service.verify_email(db, body.token)
    return {"message": "Email verified"}


@router.post("/auth/resend-verification", response_model=schemas.MessageResponse)
def resend_verification(db: DB, auth: Auth):
    service.resend_verification(db, auth.user)
    return {"message": "Verification email sent"}


@router.get("/users/me", response_model=schemas.MeResponse)
def me(db: DB, auth: Auth):
    memberships = db.scalars(
        select(Membership)
        .options(joinedload(Membership.organization))
        .where(Membership.user_id == auth.user.id)
        .order_by(Membership.created_at)
    ).all()
    return {
        **schemas.UserResponse.model_validate(auth.user).model_dump(),
        "session_expires_at": auth.session.expires_at,
        "memberships": [
            {
                "organization_id": m.organization_id,
                "organization_name": m.organization.name,
                "role": m.role,
            }
            for m in memberships
        ],
    }
