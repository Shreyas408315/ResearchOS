from typing import Literal

from pydantic import BaseModel

from app.schemas.user import UserRead


class LoginResult(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserRead
