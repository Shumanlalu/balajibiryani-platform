"""Authentication and account endpoints."""
from __future__ import annotations

import json
import smtplib
import uuid
from datetime import timedelta
from email.message import EmailMessage

import jwt
from fastapi import APIRouter, Body, Depends, Request
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings, DEFAULT_CONFIGS
from app.db import get_db
from app.errors import AppError, ok
from app.models import Role, User, UserRole, Verification
from app.schemas import (
    DeleteRequestIn,
    LoginIn,
    MfaCodeIn,
    PasswordChangeIn,
    PasswordForgotIn,
    PasswordResetIn,
    PreferencesIn,
    RefreshIn,
    RegisterIn,
    UserPatchIn,
)
from app.security import (
    CurrentUser,
    check_rate_limit,
    decode_token,
    ensure_not_locked,
    hash_password,
    issue_tokens,
    new_mfa_secret,
    otpauth_uri,
    refresh_token_from_request,
    record_failed_login,
    reset_login_failures,
    revoke_refresh,
    rotate_refresh,
    verify_mfa,
    verify_password,
)
from app.services import (
    get_config,
    jloads,
    jdumps,
    serialize_user,
    ensure_restaurant_for_owner,
    ensure_verification_for_owner,
    utcnow,
)

router = APIRouter(tags=["auth"])

ROLE_BY_SIGNUP = {
    "customer": "CUSTOMER",
    "restaurant": "RESTAURANT_ADMIN",
    "delivery": "DELIVERY_PARTNER",
}


def _role(db: Session, name: str) -> Role:
    role = db.query(Role).filter(Role.name == name).first()
    if role is None:
        role = Role(name=name, description=f"Auto-created {name} role", is_system=True)
        db.add(role)
        db.flush()
    return role


def _find_user(db: Session, value: str) -> User | None:
    identity = (value or "").strip().lower()
    return db.query(User).filter(
        (User.username == identity) | (func.lower(User.email) == identity)
    ).first()


@router.post("/auth/register")
def register(payload: RegisterIn, db: Session = Depends(get_db)):
    username = payload.username.lower()
    email = payload.email.strip().lower() if payload.email else None
    check_rate_limit(f"register:{username}", 10, 300)
    if db.query(User).filter(User.username == username).first():
        raise AppError("USERNAME_TAKEN", "That username is already taken. Try a spicier one.", 409)
    if email and db.query(User).filter(func.lower(User.email) == email).first():
        raise AppError("EMAIL_TAKEN", "That email is already registered. Try logging in instead.", 409)
    min_len = int(get_config(db, "auth.min_password_length", 8))
    if len(payload.password) < min_len:
        raise AppError(
            "WEAK_PASSWORD", f"Password needs at least {min_len} characters.", 400
        )
    role_name = ROLE_BY_SIGNUP[payload.role]
    user = User(
        public_id=str(uuid.uuid4()),
        username=username,
        email=email,
        phone=payload.phone,
        full_name=payload.full_name or (payload.restaurant_name if payload.role == "restaurant" else None),
        password_hash=hash_password(payload.password),
        is_approved=payload.role == "customer",
        onboarding_done=False,
        locale="en",
    )
    db.add(user)
    db.flush()
    if payload.role == "restaurant" and payload.restaurant_name:
        ensure_restaurant_for_owner(
            db,
            user,
            payload.restaurant_name,
            phone=payload.phone,
            email=email,
            address_line=payload.address_line,
            city=payload.city,
            pincode=payload.pincode,
        )
    else:
        db.add(UserRole(user_id=user.id, role_id=_role(db, role_name).id))
    if payload.role in {"restaurant", "delivery"}:
        ensure_verification_for_owner(
            db,
            user,
            "RESTAURANT" if payload.role == "restaurant" else "DELIVERY",
            "RESTAURANT_REGISTRATION" if payload.role == "restaurant" else "IDENTITY_PROOF",
            documents=payload.documents,
        )
    db.commit()
    tokens = issue_tokens(db, user)
    data = {"user": serialize_user(user, db), **tokens}
    return ok(data, 201)


@router.post("/auth/login")
def login(payload: LoginIn, request: Request, db: Session = Depends(get_db)):
    user = _find_user(db, payload.username)
    if user is not None:
        ensure_not_locked(user)
    if user is None or not verify_password(payload.password, user.password_hash):
        # Successful logins must never consume the retry budget; only wrong
        # credentials do. The client address keeps one typo-prone device from
        # exhausting the shared username bucket.
        client_host = request.client.host if request.client else "unknown"
        check_rate_limit(f"login:{payload.username.lower()}:{client_host}", 10, 60)
        if user is not None:
            record_failed_login(user, db)
        raise AppError("INVALID_CREDENTIALS", "Those credentials didn't match. Check and try again.", 401)
    if user.mfa_enabled:
        if not payload.mfa_code:
            # No tokens are issued until the second factor is supplied.
            return ok({"user": serialize_user(user, db), "access": None, "refresh": None, "mfa_required": True})
        if not verify_mfa(user.mfa_secret or "", payload.mfa_code):
            record_failed_login(user, db)
            raise AppError("MFA_INVALID", "That code didn't work. Check your authenticator app.", 401)
    reset_login_failures(user, db)
    user.last_login_at = utcnow()
    db.commit()
    tokens = issue_tokens(db, user)
    data = {"user": serialize_user(user, db), **tokens, "mfa_required": False}
    response = ok(data)
    response.set_cookie(
        "balajibiryani_admin_token",
        tokens["access"],
        httponly=True,
        samesite="lax",
        max_age=settings.access_token_minutes * 60,
    )
    response.set_cookie(
        "balajibiryani_admin_refresh",
        tokens["refresh"],
        httponly=True,
        samesite="lax",
        max_age=settings.refresh_token_days * 24 * 3600,
    )
    return response


@router.post("/auth/refresh")
def refresh(request: Request, payload: RefreshIn | None = Body(default=None), db: Session = Depends(get_db)):
    token = (payload.refresh if payload else None) or refresh_token_from_request(request)
    if not token:
        raise AppError("UNAUTHORIZED", "No refresh token found. Please log in again.", 401)
    user, access, new_refresh = rotate_refresh(db, token)
    data = {"access": access, "refresh": new_refresh}
    response = ok(data)
    response.set_cookie("balajibiryani_admin_token", access, httponly=True, samesite="lax")
    response.set_cookie("balajibiryani_admin_refresh", new_refresh, httponly=True, samesite="lax")
    return response


@router.post("/auth/logout")
def logout(
    request: Request,
    user: CurrentUser,
    payload: RefreshIn | None = Body(default=None),
    db: Session = Depends(get_db),
):
    # Android sends the refresh token in the body; the web admin uses a cookie.
    # Revoke only the presented session so logging out one device does not
    # sign out every other device.
    token = (payload.refresh if payload else None) or refresh_token_from_request(request)
    revoke_refresh(db, user.id, token)
    response = ok(None, 204)
    response.delete_cookie("balajibiryani_admin_token")
    response.delete_cookie("balajibiryani_admin_refresh")
    return response


@router.get("/auth/me")
def me(user: CurrentUser, db: Session = Depends(get_db)):
    return ok(serialize_user(user, db))


def _reset_token(user: User) -> str:
    now = utcnow()
    return jwt.encode(
        {
            "sub": str(user.id),
            "type": "reset",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def _send_recovery_email(user: User, token: str) -> bool:
    if not user.email or not settings.smtp_host:
        return False
    try:
        message = EmailMessage()
        message["Subject"] = "Balaji Biryani password recovery"
        message["From"] = settings.smtp_from
        message["To"] = user.email
        message.set_content(
            f"Hello {user.full_name or user.username},\n\n"
            f"Use this token within 15 minutes to reset your password: {token}\n\n"
            "If this wasn't you, ignore this message."
        )
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as client:
            if settings.smtp_user:
                client.starttls()
                client.login(settings.smtp_user, settings.smtp_password)
            client.send_message(message)
        return True
    except Exception:
        # Never reveal mail-server errors to clients; log server-side below.
        import logging

        logging.getLogger("balajibiryani").exception("Password recovery email failed")
        return False


@router.post("/auth/password/forgot")
def password_forgot(payload: PasswordForgotIn, db: Session = Depends(get_db)):
    check_rate_limit(f"recovery:{payload.username_or_email}", 5, 300)
    user = _find_user(db, payload.username_or_email)
    data: dict = {"queued": False}
    if user:
        token = _reset_token(user)
        if get_config(db, "auth.dev_recovery_tokens", settings.dev_recovery_default):
            data["recovery_token"] = token
        elif settings.smtp_host:
            data["queued"] = _send_recovery_email(user, token)
    return ok(data)


@router.post("/auth/password/reset")
def password_reset(payload: PasswordResetIn, db: Session = Depends(get_db)):
    claims = decode_token(payload.recovery_token, "reset")
    user = db.get(User, int(claims["sub"]))
    if user is None:
        raise AppError("INVALID_TOKEN", "That recovery link is no longer valid.", 400)
    min_len = int(get_config(db, "auth.min_password_length", 8))
    if len(payload.new_password) < min_len:
        raise AppError("WEAK_PASSWORD", f"Password needs at least {min_len} characters.", 400)
    user.password_hash = hash_password(payload.new_password)
    user.failed_attempts = 0
    user.locked_until = None
    revoke_refresh(db, user.id)
    return ok({"reset": True})


@router.post("/auth/mfa/enroll")
def mfa_enroll(user: CurrentUser, db: Session = Depends(get_db)):
    secret = new_mfa_secret()
    user.mfa_secret = secret
    db.commit()
    return ok({"secret": secret, "otpauth_uri": otpauth_uri(user, secret)})


@router.post("/auth/mfa/verify")
def mfa_verify(payload: MfaCodeIn, user: CurrentUser, db: Session = Depends(get_db)):
    if not user.mfa_secret or not verify_mfa(user.mfa_secret, payload.code):
        raise AppError("MFA_INVALID", "That code didn't work. Check your authenticator app.", 400)
    user.mfa_enabled = True
    db.commit()
    return ok({"mfa_enabled": True})


@router.post("/auth/mfa/disable")
def mfa_disable(payload: MfaCodeIn, user: CurrentUser, db: Session = Depends(get_db)):
    if not user.mfa_secret or not verify_mfa(user.mfa_secret, payload.code):
        raise AppError("MFA_INVALID", "That code didn't work. Check your authenticator app.", 400)
    user.mfa_enabled = False
    user.mfa_secret = None
    db.commit()
    return ok({"mfa_enabled": False})


@router.post("/auth/delete-request")
def delete_request(payload: DeleteRequestIn, user: CurrentUser, db: Session = Depends(get_db)):
    user.deletion_requested_at = utcnow()
    db.commit()
    return ok({"requested_at": user.deletion_requested_at.isoformat() + "Z", "reason": payload.reason})


@router.post("/auth/onboarding/complete")
def onboarding_complete(user: CurrentUser, db: Session = Depends(get_db)):
    user.onboarding_done = True
    db.commit()
    return ok({"onboarding_done": True})


@router.get("/users/me")
def users_me(user: CurrentUser, db: Session = Depends(get_db)):
    return ok(serialize_user(user, db))


@router.post("/users/me/change-password")
def change_password(payload: PasswordChangeIn, user: CurrentUser, db: Session = Depends(get_db)):
    if not verify_password(payload.old_password, user.password_hash):
        raise AppError("INVALID_CREDENTIALS", "That current password does not match.", 400)
    min_len = int(get_config(db, "auth.min_password_length", 8) or 8)
    if len(payload.new_password) < min_len:
        raise AppError("WEAK_PASSWORD", None, 400)
    user.password_hash = hash_password(payload.new_password)
    revoke_refresh(db, user.id)
    db.commit()
    return ok({"changed": True})


@router.patch("/users/me")
def patch_user(payload: UserPatchIn, user: CurrentUser, db: Session = Depends(get_db)):
    for key, value in payload.model_dump(exclude_none=True).items():
        setattr(user, key, value)
    db.commit()
    return ok(serialize_user(user, db))


@router.get("/users/me/preferences")
def get_preferences(user: CurrentUser):
    return ok(jloads(user.preferences_json, {}))


@router.patch("/users/me/preferences")
def patch_preferences(payload: PreferencesIn, user: CurrentUser, db: Session = Depends(get_db)):
    prefs = jloads(user.preferences_json, {})
    prefs.update(payload.model_dump(exclude_none=True))
    user.preferences_json = json.dumps(prefs, ensure_ascii=False, default=str)
    db.commit()
    return ok(prefs)
