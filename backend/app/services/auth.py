import logging
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import unauthorized
from app.core.security import digest, passwords, verify_password
from app.models import AuthSession, User
from app.schemas.user import Credentials, Registration

logger = logging.getLogger(__name__)


def register(db: Session, data: Registration) -> User:
    user = User(
        email=data.email,
        full_name=data.full_name,
        hashed_password=passwords.hash(data.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.scalar(select(User.id).where(User.email == data.email)):
            raise HTTPException(
                409, "An account with this email already exists."
            ) from None
        raise
    logger.info("Account created")
    return user


def login(db: Session, data: Credentials) -> tuple[User, AuthSession, str]:
    user = db.scalar(select(User).where(User.email == data.email))
    if (
        not verify_password(data.password, user.hashed_password if user else None)
        or not user
        or not user.is_active
    ):
        raise HTTPException(
            401, "Incorrect email or password.", headers={"WWW-Authenticate": "Bearer"}
        )
    if passwords.check_needs_rehash(user.hashed_password):
        user.hashed_password = passwords.hash(data.password)
    db.execute(delete(AuthSession).where(AuthSession.expires_at <= func.now()))
    token = secrets.token_urlsafe(48)
    session = AuthSession(
        user_id=user.id,
        refresh_digest=digest(token),
        expires_at=datetime.now(UTC) + timedelta(days=settings().refresh_token_days),
    )
    db.add(session)
    db.commit()
    return user, session, token


def rotate(db: Session, previous: str | None) -> tuple[User, AuthSession, str]:
    if not previous:
        raise unauthorized()
    token = secrets.token_urlsafe(48)
    # One atomic compare-and-replace. Concurrent requests cannot both spend a cookie.
    session = db.scalar(
        update(AuthSession)
        .where(
            AuthSession.refresh_digest == digest(previous),
            AuthSession.expires_at > func.now(),
        )
        .values(refresh_digest=digest(token))
        .returning(AuthSession)
    )
    if not session:
        raise unauthorized()
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise unauthorized()
    db.commit()
    return user, session, token


def revoke(db: Session, token: str | None) -> None:
    if token:
        db.execute(
            delete(AuthSession).where(AuthSession.refresh_digest == digest(token))
        )
        db.commit()
