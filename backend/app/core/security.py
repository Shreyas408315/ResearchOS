import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import settings

passwords = PasswordHasher()
_dummy_hash = passwords.hash(secrets.token_urlsafe(32))


def verify_password(password: str, stored: str | None) -> bool:
    try:
        return passwords.verify(stored or _dummy_hash, password) and stored is not None
    except VerifyMismatchError:
        return False


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_access(user_id: UUID, session_id: UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": now,
            "iss": "researchos",
            "jti": str(uuid4()),
            "exp": now + timedelta(minutes=settings().access_token_minutes),
        },
        settings().jwt_secret.get_secret_value(),
        algorithm="HS256",
    )


def decode_access(token: str) -> tuple[UUID, UUID]:
    claims = jwt.decode(
        token,
        settings().jwt_secret.get_secret_value(),
        algorithms=["HS256"],
        issuer="researchos",
        options={"require": ["exp", "iat", "sub", "sid"]},
    )
    return UUID(claims["sub"]), UUID(claims["sid"])
