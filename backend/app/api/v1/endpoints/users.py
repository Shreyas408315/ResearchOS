from fastapi import APIRouter

from app.core.dependencies import CurrentUser
from app.schemas.user import UserRead

router = APIRouter(tags=["Authentication"])


@router.get("/auth/me", response_model=UserRead)
def me(user: CurrentUser):
    return user
