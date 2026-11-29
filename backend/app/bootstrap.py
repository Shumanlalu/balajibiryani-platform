"""Secure first-time production provisioning.

The public owner account is never created by registration or demo seeding. In
production it is created once from secret environment variables supplied by the
hosting provider (Vercel encrypted environment variables in our deployment).
"""
from __future__ import annotations

import hashlib
import os
import uuid

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Role, User, UserRole
from app.seed import seed_baseline, seed_demo
from app.security import hash_password
from app.services import get_config, set_config, utcnow


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def ensure_production_owner() -> None:
    """Seed baseline RBAC and create the owner exactly once when configured."""
    init_db()
    seed_baseline()
    if not settings.is_prod:
        if os.getenv("SEED_DEMO") == "1":
            seed_demo()
        return

    username = _env("BALAJI_OWNER_USERNAME", "owner").lower()
    password = _env("BALAJI_OWNER_PASSWORD")
    fingerprint = hashlib.sha256(password.encode("utf-8")).hexdigest() if password else ""
    with SessionLocal() as db:
        owner_role = db.query(Role).filter(Role.name == "OWNER").first()
        if owner_role is None:
            raise RuntimeError("OWNER role is missing. Baseline seeding failed.")
        already = db.query(UserRole).filter(UserRole.role_id == owner_role.id).first()
        if not username:
            raise RuntimeError("BALAJI_OWNER_USERNAME must not be empty.")
        if password and len(password) < 12:
            raise RuntimeError("BALAJI_OWNER_PASSWORD must be at least 12 characters.")
        if already is None and len(password) < 12:
            raise RuntimeError(
                "BALAJI_OWNER_PASSWORD must be at least 12 characters for first-time setup."
            )

        if already is not None:
            # Rotate the existing owner even if the configured username changed.
            user = (
                db.query(User)
                .join(UserRole)
                .filter(UserRole.role_id == owner_role.id)
                .first()
            )
            if user is None:
                return
        else:
            user = db.query(User).filter(User.username == username).first()
        if user is None:
            user = User(
                public_id=str(uuid.uuid4()),
                username=username,
                password_hash=hash_password(password),
                email=_env("BALAJI_OWNER_EMAIL") or None,
                full_name=_env("BALAJI_OWNER_NAME") or "Platform Owner",
                is_active=True,
                is_approved=True,
                onboarding_done=True,
                locale="en",
                created_at=utcnow(),
            )
            db.add(user)
            db.flush()
            set_config(db, "auth.owner_password_fingerprint", fingerprint, user.id)
        else:
            current = str(get_config(db, "auth.owner_password_fingerprint", "") or "")
            if password and fingerprint and current != fingerprint:
                # Explicit env rotation: update the hash only when the supplied
                # password actually changed. No secret is written to logs.
                user.password_hash = hash_password(password)
                set_config(db, "auth.owner_password_fingerprint", fingerprint, user.id)
            user.is_active = True
            user.is_approved = True
        if already is None:
            db.add(UserRole(user_id=user.id, role_id=owner_role.id, restaurant_id=None))
        db.commit()
