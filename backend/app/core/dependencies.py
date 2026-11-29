from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import decode_access
from app.db.session import get_db
from app.models import AuthSession, User

DB = Annotated[Session, Depends(get_db)]
Bearer = Annotated[
    HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
]


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "Please sign in to continue.", headers={"WWW-Authenticate": "Bearer"}
    )


def current_user(db: DB, bearer: Bearer) -> User:
    if not bearer:
        raise unauthorized()
    try:
        uid, sid = decode_access(bearer.credentials)
    except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
        raise unauthorized() from None
    user = db.scalar(
        select(User)
        .join(AuthSession)
        .where(
            User.id == uid,
            User.is_active.is_(True),
            AuthSession.id == sid,
            AuthSession.expires_at > func.now(),
        )
    )
    if user is None:
        raise unauthorized()
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def browser_request(
    x_researchos_request: Annotated[str | None, Header()] = None,
) -> None:
    # Cross-origin browsers cannot send this header without a successful CORS preflight.
    if x_researchos_request != "1":
        raise HTTPException(403, "Missing session request header.")
