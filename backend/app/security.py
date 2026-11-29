"""Authentication, JWT, RBAC, restaurant scoping, TOTP and lockout helpers."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

import bcrypt
import jwt
import pyotp
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import AppError
from app.models import Permission, RefreshToken, Role, Staff, User, UserRole

ADMIN_COOKIES = ("balajibiryani_admin_token", "balajibiryani_token")
REFRESH_COOKIES = ("balajibiryani_admin_refresh", "balajibiryani_refresh")

MAX_LOGIN_FAILURES = 5
LOCKOUT_MINUTES = 15


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------
def _password_bytes(password: str) -> bytes:
    """bcrypt silently truncates at 72 bytes; do it explicitly on both sides."""
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_password_bytes(password), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_password_bytes(password), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(user: User) -> str:
    now = _now()
    payload = {
        "sub": str(user.id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_minutes)).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_refresh_token(user: User) -> tuple[str, str]:
    now = _now()
    jti = uuid.uuid4().hex
    payload = {
        "sub": str(user.id),
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.refresh_token_days)).timestamp()),
        "jti": jti,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm), jti


def decode_token(token: str, expected_type: str = "access") -> dict[str, Any]:
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm], options={"require": ["exp", "sub"]}
        )
    except jwt.ExpiredSignatureError:
        raise AppError("UNAUTHORIZED", "Your session expired. Time for a fresh chai and login.", 401)
    except jwt.InvalidTokenError:
        raise AppError("UNAUTHORIZED", "That token is not valid. Please log in again.", 401)
    if payload.get("type") != expected_type:
        raise AppError("UNAUTHORIZED", "Wrong kind of token for this door. Please log in again.", 401)
    return payload


def issue_tokens(db: Session, user: User) -> dict[str, str]:
    access = create_access_token(user)
    refresh, jti = create_refresh_token(user)
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_token(refresh),
            expires_at=(_now() + timedelta(days=settings.refresh_token_days)).replace(tzinfo=None),
            revoked=False,
        )
    )
    db.commit()
    return {"access": access, "refresh": refresh, "jti": jti}


def rotate_refresh(db: Session, token: str) -> tuple[User, str, str]:
    payload = decode_token(token, "refresh")
    row = db.query(RefreshToken).filter(RefreshToken.token_hash == hash_token(token)).first()
    if row is None or row.revoked or row.expires_at < _now().replace(tzinfo=None):
        raise AppError("UNAUTHORIZED", "That refresh token has already been used. Please log in again.", 401)
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active or user.deleted_at is not None:
        raise AppError("UNAUTHORIZED", "This account cannot be used right now.", 401)
    row.revoked = True
    tokens = issue_tokens(db, user)
    return user, tokens["access"], tokens["refresh"]


def revoke_refresh(db: Session, user_id: int, token: str | None = None) -> None:
    query = db.query(RefreshToken).filter(
        RefreshToken.user_id == user_id, RefreshToken.revoked.is_(False)
    )
    if token:
        query = query.filter(RefreshToken.token_hash == hash_token(token))
    for row in query.all():
        row.revoked = True
    db.commit()


# ---------------------------------------------------------------------------
# Request token extraction / current user
# ---------------------------------------------------------------------------
def _header_token(request: Request, header: str) -> str | None:
    value = request.headers.get(header)
    if not value:
        return None
    parts = value.strip().split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return parts[0] if len(parts) == 1 else None


def access_token_from_request(request: Request) -> str | None:
    """Authorization header first, then web-admin cookies. Validation is identical."""
    token = _header_token(request, "Authorization")
    if token:
        return token
    for name in ADMIN_COOKIES:
        if request.cookies.get(name):
            return request.cookies[name]
    return None


def refresh_token_from_request(request: Request) -> str | None:
    for name in REFRESH_COOKIES:
        if request.cookies.get(name):
            return request.cookies[name]
    return None


def get_current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    token = access_token_from_request(request)
    if not token:
        raise AppError("UNAUTHORIZED", "Please log in first. The kitchen needs to know who you are.", 401)
    payload = decode_token(token, "access")
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active or user.deleted_at is not None:
        raise AppError("UNAUTHORIZED", "This account is not available. Please contact support.", 401)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[Session, Depends(get_db)]


# ---------------------------------------------------------------------------
# Roles and permissions
# ---------------------------------------------------------------------------
def role_names(user: User) -> set[str]:
    return {link.role.name for link in user.user_roles if link.role is not None}


def primary_role(user: User) -> str:
    names = role_names(user)
    for name in (
        "OWNER",
        "CEO",
        "SUPPORT",
        "FINANCE",
        "OPERATIONS",
        "DELIVERY_OPERATIONS",
        "RESTAURANT_ADMIN",
        "RESTAURANT_STAFF",
        "DELIVERY_PARTNER",
        "CUSTOMER",
    ):
        if name in names:
            return name
    return next(iter(names), "CUSTOMER")


def effective_permissions(user: User) -> set[str]:
    codes: set[str] = set()
    for link in user.user_roles:
        if link.role is None:
            continue
        for permission in link.role.permissions:
            codes.add(permission.code)
    return codes


def has_permission(user: User, *codes: str) -> bool:
    effective = effective_permissions(user)
    return "*" in effective or any(code in effective for code in codes)


def has_explicit_permission(user: User, code: str) -> bool:
    """Wildcard does not count; used for sensitive permissions like messages.read."""
    return any(
        link.role is not None
        and any(permission.code == code for permission in link.role.permissions)
        for link in user.user_roles
    )


def require_approved(user: User) -> User:
    if not user.is_approved:
        raise AppError(
            "ACCOUNT_PENDING",
            "Your account is still warming up in the verification queue. Hang tight!",
            403,
        )
    return user


def require_permission(*codes: str) -> Callable[..., User]:
    def dependency(user: CurrentUser) -> User:
        if not has_permission(user, *codes):
            raise AppError(
                "FORBIDDEN",
                "You don't have the keys to this cupboard. Ask an admin nicely.",
                403,
            )
        return user

    return dependency


def require_role(*names: str) -> Callable[..., User]:
    def dependency(user: CurrentUser) -> User:
        if not (role_names(user) & set(names)):
            raise AppError("FORBIDDEN", "This area is for a different crew.", 403)
        return user

    return dependency


def require_explicit_permission(code: str) -> Callable[..., User]:
    def dependency(user: CurrentUser) -> User:
        if not has_explicit_permission(user, code):
            raise AppError(
                "FORBIDDEN",
                "Reading private messages needs a special badge and a good reason.",
                403,
            )
        return user

    return dependency


def restaurant_scope_ids(user: User) -> set[int]:
    ids = {
        link.restaurant_id
        for link in user.user_roles
        if link.restaurant_id is not None
    }
    ids.update(entry.restaurant_id for entry in user.staff_entries if entry.is_active)
    return ids


def require_restaurant_scope(
    restaurant_id: int,
    user: User,
    db: Session,
    permission: str | None = "restaurants.manage",
) -> None:
    """Scope wins over global permissions for restaurant-bound users.

    A user who has any restaurant scope (owner/staff link) must act only inside
    that scope. Only truly global operators without a restaurant link may use
    the global permission escape hatch.
    """
    if restaurant_id in restaurant_scope_ids(user):
        return
    has_scope = any(link.restaurant_id is not None for link in user.user_roles) or any(
        entry.is_active for entry in user.staff_entries
    )
    if has_scope:
        raise AppError(
            "FORBIDDEN",
            "That restaurant belongs to a different kitchen. Your spoon stays here.",
            403,
        )
    if permission and has_permission(user, permission):
        return
    raise AppError(
        "FORBIDDEN",
        "That restaurant belongs to a different kitchen. Your spoon stays here.",
        403,
    )


def require_owner_or_admin(user: User, owner_user_id: int | None) -> None:
    if owner_user_id is not None and owner_user_id == user.id:
        return
    if has_permission(user, "restaurants.manage", "*"):
        return
    raise AppError("FORBIDDEN", "Not your restaurant, not your recipe.", 403)


# ---------------------------------------------------------------------------
# MFA / TOTP
# ---------------------------------------------------------------------------
def new_mfa_secret() -> str:
    return pyotp.random_base32()


def otpauth_uri(user: User, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name="Balaji Biryani")


def verify_mfa(secret: str, code: str) -> bool:
    try:
        return bool(code) and pyotp.TOTP(secret).verify(str(code).strip(), valid_window=1)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Lockout + simple in-process rate limiting
# ---------------------------------------------------------------------------
def ensure_not_locked(user: User) -> None:
    if user.locked_until and user.locked_until > _now().replace(tzinfo=None):
        raise AppError(
            "ACCOUNT_LOCKED",
            "Too many wrong passwords. The bouncer has you on a 15 minute timeout.",
            423,
        )


def record_failed_login(user: User, db: Session) -> None:
    now = _now().replace(tzinfo=None)
    # Old failures must not accumulate forever and lock an account on one typo.
    if user.locked_until and user.locked_until <= now:
        user.locked_until = None
        user.failed_attempts = 0
    user.failed_attempts = (user.failed_attempts or 0) + 1
    if user.failed_attempts >= MAX_LOGIN_FAILURES:
        user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
        user.failed_attempts = 0
    db.commit()


def reset_login_failures(user: User, db: Session) -> None:
    user.failed_attempts = 0
    user.locked_until = None
    db.commit()


_rate_lock = threading.Lock()
_rate_buckets: dict[str, deque[float]] = {}


def check_rate_limit(key: str, limit: int = 20, window_seconds: int = 60) -> None:
    """Cheap in-process limiter. A reverse proxy should also rate-limit in prod."""
    now = time.monotonic()
    with _rate_lock:
        bucket = _rate_buckets.setdefault(key, deque())
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            raise AppError(
                "RATE_LIMITED",
                "Slow down a little — even our chefs need a moment between orders.",
                429,
                retryable=True,
            )
        bucket.append(now)


def public_id(prefix: str = "BH") -> str:
    stamp = _now().strftime("%Y%m%d")
    return f"{prefix}-{stamp}-{secrets.token_hex(4).upper()}"
