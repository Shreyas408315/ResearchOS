from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response

from app.core.config import settings
from app.core.dependencies import DB, browser_request
from app.core.security import issue_access
from app.models import AuthSession, User
from app.schemas.auth import LoginResult
from app.schemas.user import Credentials, Registration, UserRead
from app.services import auth

router = APIRouter(prefix="/auth", tags=["Authentication"])
COOKIE = "researchos_refresh"
COOKIE_PATH = "/api/v1/auth"


def session_response(
    response: Response, user: User, session: AuthSession, token: str
) -> LoginResult:
    remaining = session.expires_at.replace(tzinfo=UTC) - datetime.now(UTC)
    response.set_cookie(
        COOKIE,
        token,
        max_age=max(0, int(remaining.total_seconds())),
        path=COOKIE_PATH,
        secure=settings().cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return LoginResult(
        access_token=issue_access(user.id, session.id),
        user=UserRead.model_validate(user),
    )


@router.post("/register", response_model=UserRead, status_code=201)
def register(data: Registration, db: DB):
    return auth.register(db, data)


@router.post(
    "/login", response_model=LoginResult, dependencies=[Depends(browser_request)]
)
def login(data: Credentials, db: DB, response: Response):
    return session_response(response, *auth.login(db, data))


@router.post(
    "/refresh", response_model=LoginResult, dependencies=[Depends(browser_request)]
)
def refresh(request: Request, response: Response, db: DB):
    return session_response(response, *auth.rotate(db, request.cookies.get(COOKIE)))


@router.post("/logout", status_code=204, dependencies=[Depends(browser_request)])
def logout(request: Request, db: DB) -> Response:
    auth.revoke(db, request.cookies.get(COOKIE))
    response = Response(status_code=204)
    response.delete_cookie(
        COOKIE,
        path=COOKIE_PATH,
        secure=settings().cookie_secure,
        httponly=True,
        samesite="strict",
    )
    return response
