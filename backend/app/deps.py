"""FastAPI "dependencies": small functions FastAPI runs before an endpoint.

Any endpoint that takes `auth: Auth` requires a logged-in user. For requests that
change data it also checks the CSRF token, so no endpoint can forget to.
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import Forbidden, Unauthorized
from app.database import get_db
from app.models import User, UserSession
from app.modules.auth import repository as auth_repo

SESSION_COOKIE = "pulseops_session"
CSRF_COOKIE = "pulseops_csrf"
CSRF_HEADER = "X-CSRF-Token"

DB = Annotated[Session, Depends(get_db)]


@dataclass
class AuthContext:
    user: User
    session: UserSession


def current_auth(request: Request, db: DB) -> AuthContext:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise Unauthorized("Please log in")
    session = auth_repo.get_active_session(db, security.hash_token(token))
    if session is None:
        raise Unauthorized("Your session has ended. Please log in again.")

    # CSRF: another website can make your browser SEND the cookie, but it cannot READ it,
    # so it cannot copy the matching token into this header.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        sent = request.headers.get(CSRF_HEADER, "")
        if not security.constant_time_equals(sent, session.csrf_token):
            raise Forbidden("Missing or wrong CSRF token")
    return AuthContext(user=session.user, session=session)


Auth = Annotated[AuthContext, Depends(current_auth)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


ClientIP = Annotated[str, Depends(client_ip)]
