"""Auth helpers and FastAPI dependencies: bcrypt hashing, JWT (24h), current user, role checks."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, Request
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.errors import ApiError
from app.models import User

COOKIE_NAME = "symbio_token"
JWT_ALGORITHM = "HS256"

_pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return _pwd.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _pwd.verify(password, password_hash)


def create_token(user_id: int) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(hours=settings.jwt_expire_hours),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def _token_from_request(request: Request) -> str | None:
    """httpOnly cookie (browser) first, then `Authorization: Bearer` (API clients)."""
    cookie = request.cookies.get(COOKIE_NAME)
    if cookie:
        return cookie
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer" and value:
        return value
    return None


_NOT_LOGGED_IN = ApiError(401, "not_authenticated", "Please log in to continue.")


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> User | None:
    """The logged-in user, or None (missing/invalid/expired token or deleted user)."""
    token = _token_from_request(request)
    if not token:
        return None
    try:
        payload = jwt.decode(token, get_settings().jwt_secret, algorithms=[JWT_ALGORITHM])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
    return db.get(User, user_id)


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    if user is None:
        raise _NOT_LOGGED_IN
    return user


def require_role(role: str) -> Callable[[User], User]:
    """Dependency factory: `Depends(require_role("supplier"))`. A 'both' user passes either check."""

    def _check(user: User = Depends(get_current_user)) -> User:
        if user.role != role and user.role != "both":
            raise ApiError(403, "wrong_role", f"This action is only for {role} accounts.")
        return user

    return _check
