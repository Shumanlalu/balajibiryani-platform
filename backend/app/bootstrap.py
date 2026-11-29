"""Secure first-time production provisioning.

The public owner account is never created by registration or demo seeding. In
production it is created once from secret environment variables supplied by the
hosting provider (Vercel encrypted environment variables in our deployment).
"""
from __future__ import annotations

import os
import uuid

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Role, User, UserRole
from app.seed import seed_baseline, seed_demo
from app.security import hash_password
from app.services import utcnow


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
    with SessionLocal() as db:
        owner_role = db.query(Role).filter(Role.name == "OWNER").first()
        if owner_role is None:
            raise RuntimeError("OWNER role is missing. Baseline seeding failed.")
        already = db.query(UserRole).filter(UserRole.role_id == owner_role.id).first()
        if already is not None:
            return
        if len(password) < 12:
            raise RuntimeError(
                "BALAJI_OWNER_PASSWORD must be at least 12 characters for first-time setup."
            )
        if not username:
            raise RuntimeError("BALAJI_OWNER_USERNAME must not be empty.")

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
        else:
            user.password_hash = hash_password(password)
            user.is_active = True
            user.is_approved = True
        db.add(UserRole(user_id=user.id, role_id=owner_role.id, restaurant_id=None))
        db.commit()
