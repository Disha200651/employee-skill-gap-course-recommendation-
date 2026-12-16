"""JWT authentication, password hashing, and role-based access dependencies."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import User

# bcrypt hasher keeps hashes portable across common Python versions.
_password_hash = PasswordHash((BcryptHasher(),))
_bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bool(_password_hash.verify(password, password_hash))
    except Exception:
        return False


def _create_token(user: User, token_type: str, expires_delta: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "role": user.role,
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user: User) -> str:
    return _create_token(user, "access", timedelta(minutes=settings.access_token_minutes))


def create_refresh_token(user: User) -> str:
    return _create_token(user, "refresh", timedelta(days=settings.refresh_token_days))


def create_token_pair(user: User) -> dict[str, str]:
    return {
        "access_token": create_access_token(user),
        "refresh_token": create_refresh_token(user),
        "token_type": "bearer",
    }


def _unauthorized(message: str = "Could not validate credentials") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=message,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except InvalidTokenError as exc:
        raise _unauthorized("Token is invalid or expired") from exc
    if payload.get("type") != expected_type:
        raise _unauthorized(f"Expected a {expected_type} token")
    if not payload.get("sub"):
        raise _unauthorized()
    return payload


def get_user_from_token(token: str, token_type: str, db: Session) -> User:
    payload = decode_token(token, expected_type=token_type)
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError) as exc:
        raise _unauthorized() from exc
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("User not found or inactive")
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Authentication required")
    return get_user_from_token(credentials.credentials, "access", db)


def require_hr(user: User = Depends(get_current_user)) -> User:
    if user.role != "hr_manager":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="HR manager access required")
    return user


def require_manager(user: User = Depends(get_current_user)) -> User:
    if user.role not in {"manager", "hr_manager"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Manager access required")
    return user


def user_to_dict(user: User) -> dict[str, Any]:
    employee = user.employee
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "employee_id": user.employee_id,
        "employee_code": employee.code if employee else None,
    }
