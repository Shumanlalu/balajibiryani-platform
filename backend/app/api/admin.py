"""Admin JSON API: generic CRUD, order operations, roles, audit, backups, audio."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import and_, delete as sql_delete
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal, engine, get_db, init_db
from app.errors import AppError, ok
from app.models import (
    AudioAsset,
    Backup,
    Banner,
    Base,
    Config,
    Coupon,
    Delivery,
    IssueReport,
    Notification,
    Order,
    Payout,
    Payment,
    Permission,
    Refund,
    Restaurant,
    Review,
    Role,
    RolePermission,
    Staff,
    SupportTicket,
    User,
    UserRole,
    Verification,
)
from app.schemas import (
    AssignIn,
    AudioPatchIn,
    ConfigPatchIn,
    MaintenanceIn,
    ReasonIn,
    ReassignIn,
    RefundIn,
    RoleIn,
    RolePatchIn,
    RolePermissionsIn,
    UserRolesIn,
    VerifyIn,
)
from app.security import (
    CurrentUser,
    check_rate_limit,
    has_permission,
    hash_password,
    require_explicit_permission,
    require_permission,
    restaurant_scope_ids,
    role_names,
)
from app.services import (
    assign_partner,
    audit,
    conditional_ok,
    create_refund,
    get_config,
    iso,
    jloads,
    live_deliveries,
    model_dict,
    serialize_config,
    serialize_coupon,
    serialize_order,
    serialize_restaurant,
    slugify,
    serialize_user,
    set_config,
    transition_order,
    utcnow,
)
from app.uploads import (
    AUDIO_EXTS,
    public_path,
    read_stored_file,
    save_bytes,
    save_upload,
    stored_file_name,
)

router = APIRouter(tags=["admin"])

RESOURCE_MAP: dict[str, tuple[Any, str, str]] = {
    "users": (User, "users.view", "users.manage"),
    "restaurants": (Restaurant, "restaurants.view", "restaurants.manage"),
    "partners": (User, "partners.view", "partners.manage"),
    "orders": (Order, "orders.view", "orders.cancel"),
    "coupons": (Coupon, "coupons.manage", "coupons.manage"),
    "banners": (Banner, "banners.manage", "banners.manage"),
    "notifications": (Notification, "notifications.manage", "notifications.manage"),
    "support_tickets": (SupportTicket, "support.manage", "support.manage"),
    "issue_reports": (IssueReport, "complaints.manage", "complaints.manage"),
    "payouts": (Payout, "payouts.view", "payouts.manage"),
    "verifications": (Verification, "restaurants.view", "restaurants.manage"),
    "staff": (Staff, "restaurant.staff.manage", "restaurant.staff.manage"),
    "audio_assets": (AudioAsset, "audio.manage", "audio.manage"),
    "configs": (Config, "config.manage", "config.manage"),
    "roles": (Role, "roles.manage", "roles.manage"),
    "permissions": (Permission, "roles.manage", "roles.manage"),
    "backups": (Backup, "backups.manage", "backups.manage"),
    "payments": (Payment, "payments.view", "payments.manage"),
    "refunds": (Refund, "refunds.manage", "refunds.manage"),
}

NON_DELETABLE = {"orders", "payments", "refunds", "configs", "backups", "permissions"}
NON_CREATABLE = {"backups", "permissions", "payments", "refunds", "verifications"}

# Generic CRUD must never bypass a business workflow or the audit trail.
WORKFLOW_PROTECTED: dict[str, set[str]] = {
    "orders": {
        "status",
        "payment_status",
        "total_cents",
        "public_id",
        "idempotency_key",
        "approved_at",
        "approved_by",
        "rejection_reason",
    },
    "payments": {"status", "amount_cents", "provider", "payment_ref", "paid_at"},
    "refunds": {"status", "amount_cents", "provider_ref"},
    "verifications": {"status", "reviewed_by", "reviewed_at", "note"},
    "roles": {"is_system"},
    # Approval is a workflow action handled by /admin/restaurants/{id}/verify.
    # These fields must never be changed by generic form saves.
    "restaurants": {"owner_user_id", "approval_status", "verified_at", "avg_rating", "created_at", "updated_at"},
}


def _scoped_restaurant_ids(user: User) -> set[int] | None:
    """Return restaurant scope for restaurant-bound users; None means global."""
    ids = restaurant_scope_ids(user)
    return ids if ids else None


def _assert_row_in_scope(resource: str, row: Any, user: User) -> None:
    ids = _scoped_restaurant_ids(user)
    if ids is None:
        return
    owner_id = None
    if resource == "restaurants" and isinstance(row, Restaurant):
        owner_id = row.id
    elif resource == "orders" and isinstance(row, Order):
        owner_id = row.restaurant_id
    elif resource == "staff" and isinstance(row, Staff):
        owner_id = row.restaurant_id
    if owner_id is not None and owner_id not in ids:
        raise AppError("NOT_FOUND", "That item isn't in the system.", 404)


def _serialize(db: Session, resource: str, obj: Any) -> dict[str, Any]:
    if resource in ("users", "partners"):
        return serialize_user(obj, db)
    if resource == "restaurants":
        return serialize_restaurant(obj)
    if resource == "orders":
        return serialize_order(obj, db, include_items=False)
    if resource == "coupons":
        return serialize_coupon(obj)
    if resource == "configs":
        return serialize_config(obj)
    if resource == "roles":
        data = model_dict(obj)
        data["permission_codes"] = [
            permission.code
            for permission in (
                db.query(Permission)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .filter(RolePermission.role_id == obj.id)
                .order_by(Permission.code)
                .all()
            )
        ]
        return data
    if resource == "audio_assets" and isinstance(obj, AudioAsset):
        data = model_dict(obj)
        data["url"] = public_path(obj.file_path)
        return data
    return model_dict(obj)


def _resource(resource: str, user: User, write: bool = False) -> tuple[Any, str, str]:
    spec = RESOURCE_MAP.get(resource)
    if spec is None:
        raise AppError("NOT_FOUND", "No such admin resource. Check the map on the wall.", 404)
    model, view_perm, write_perm = spec
    allowed = has_permission(user, write_perm if write else view_perm, "*")
    if not write and not allowed:
        # A reviewer with manage rights can also read the same list. This keeps
        # the verification queue usable without granting any new write access.
        allowed = has_permission(user, write_perm, "*")
    if not allowed:
        raise AppError("FORBIDDEN", "You don't have access to this admin section.", 403)
    return model, view_perm, write_perm


# ---------------------------------------------------------------------------
# Dashboard / health / analytics
# ---------------------------------------------------------------------------
@router.get("/admin/dashboard")
def dashboard(
    user: User = Depends(require_permission("analytics.view", "orders.view", "users.view", "*")),
    db: Session = Depends(get_db),
):
    def count(model: Any, *conditions: Any) -> int:
        stmt = select(func.count(model.id))
        for condition in conditions:
            stmt = stmt.where(condition)
        return int(db.scalar(stmt) or 0)

    recent = (
        db.query(Order)
        .order_by(Order.created_at.desc())
        .limit(8)
        .all()
    )
    today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    refund_today_cents = int(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_cents), 0)).where(
                Refund.status == "COMPLETED", Refund.created_at >= today
            )
        )
        or 0
    )
    revenue_today_cents = int(
        db.scalar(
            select(func.coalesce(func.sum(Order.total_cents), 0)).where(
                Order.created_at >= today,
                Order.status.notin_(["CANCELLED", "REJECTED"]),
            )
        )
        or 0
    )
    return ok(
        {
            "users": count(User),
            "restaurants": count(Restaurant),
            "pending_restaurants": count(Restaurant, Restaurant.approval_status == "PENDING"),
            "orders": count(Order),
            "pending_orders": count(Order, Order.status == "PENDING_APPROVAL"),
            "deliveries": count(Delivery),
            "open_tickets": count(SupportTicket, SupportTicket.status == "OPEN"),
            "delivered_today": count(Order, Order.status == "DELIVERED", Order.created_at >= today),
            "refunds_today_cents": refund_today_cents,
            "revenue_today_cents": max(0, revenue_today_cents - refund_today_cents),
            "revenue_cents": max(
                0,
                int(
                    db.scalar(
                        select(func.coalesce(func.sum(Order.total_cents), 0)).where(
                            Order.status.notin_(["CANCELLED", "REJECTED"])
                        )
                    )
                    or 0
                )
                - int(
                    db.scalar(
                        select(func.coalesce(func.sum(Refund.amount_cents), 0)).where(
                            Refund.status == "COMPLETED"
                        )
                    )
                    or 0
                ),
            ),
            "recent_orders": [serialize_order(order, db, include_items=False) for order in recent],
        }
    )


@router.get("/admin/live-deliveries")
def live_delivery_map(
    request: Request,
    user: User = Depends(require_permission("delivery.live_view")),
    db: Session = Depends(get_db),
):
    """Current delivery positions for authorized operations staff only."""
    check_rate_limit(f"admin:live:{user.id}", limit=60, window_seconds=60)
    items = live_deliveries(db)
    return conditional_ok(
        {
            "items": items,
            "total": len(items),
            "server_time": iso(utcnow()),
            "note": "Current positions only; no location history is stored or returned.",
        },
        request,
    )


@router.get("/admin/analytics")
def analytics(
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    user: User = Depends(require_permission("analytics.view", "*")),
    db: Session = Depends(get_db),
):
    try:
        start = datetime.fromisoformat(from_).replace(tzinfo=None) if from_ else utcnow() - timedelta(days=30)
        end = datetime.fromisoformat(to).replace(tzinfo=None) if to else utcnow()
    except ValueError:
        raise AppError("VALIDATION_ERROR", "Please send from/to as ISO dates.", 400)
    rows = (
        db.query(Order)
        .filter(Order.created_at >= start, Order.created_at <= end)
        .order_by(Order.created_at)
        .all()
    )
    by_day: dict[str, dict[str, int]] = {}
    by_status: dict[str, int] = {}
    restaurant_counts: dict[int, int] = {}
    revenue_cents = 0
    delivered = 0
    for order in rows:
        key = order.created_at.date().isoformat()
        entry = by_day.setdefault(key, {"orders": 0, "revenue_cents": 0})
        entry["orders"] += 1
        by_status[order.status] = by_status.get(order.status, 0) + 1
        if order.status == "DELIVERED":
            delivered += 1
        if order.status not in ("CANCELLED", "REJECTED"):
            entry["revenue_cents"] += order.total_cents
            revenue_cents += order.total_cents
            if order.restaurant_id:
                restaurant_counts[order.restaurant_id] = restaurant_counts.get(order.restaurant_id, 0) + 1
    refund_cents = int(
        db.scalar(
            select(func.coalesce(func.sum(Refund.amount_cents), 0)).where(
                Refund.status == "COMPLETED",
                Refund.created_at >= start,
                Refund.created_at <= end,
            )
        )
        or 0
    )
    revenue_cents = max(0, revenue_cents - refund_cents)
    billable = sum(1 for row in rows if row.status not in ("CANCELLED", "REJECTED"))
    names = {
        row.id: row.name
        for row in db.query(Restaurant).filter(Restaurant.id.in_(restaurant_counts)).all()
    } if restaurant_counts else {}
    top_restaurants = [
        {
            "restaurant_id": restaurant_id,
            "name": names.get(restaurant_id, f"Restaurant #{restaurant_id}"),
            "orders": orders,
        }
        for restaurant_id, orders in sorted(restaurant_counts.items(), key=lambda item: item[1], reverse=True)[:10]
    ]
    return ok(
        {
            "from": iso(start),
            "to": iso(end),
            "total_orders": len(rows),
            "total_cents": revenue_cents,
            "revenue_cents": revenue_cents,
            "refunds_cents": refund_cents,
            "delivered": delivered,
            "average_order_cents": revenue_cents // billable if billable else 0,
            "by_status": by_status,
            "top_restaurants": top_restaurants,
            "days": [{"date": key, **value} for key, value in sorted(by_day.items())],
        }
    )


@router.get("/admin/health")
def health(user: User = Depends(require_permission("analytics.view", "maintenance.manage", "*")), db: Session = Depends(get_db)):
    try:
        db.execute(select(func.now()) if engine.dialect.name != "sqlite" else select(func.count(Config.key)))
        database_ok = True
    except Exception:
        database_ok = False
    return ok(
        {
            "database": "ok" if database_ok else "unhealthy",
            "dialect": engine.dialect.name,
            "maintenance": bool(get_config(db, "maintenance.enabled", False)),
            "tables": len(Base.metadata.tables),
            "checked_at": iso(utcnow()),
        }
    )


# ---------------------------------------------------------------------------
# Explicit admin order operations
# ---------------------------------------------------------------------------
def _admin_order(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise AppError("NOT_FOUND", "That order is not in the system.", 404)
    return order


def _partner(db: Session, partner_id: int) -> User:
    partner = db.get(User, partner_id)
    if partner is None or "DELIVERY_PARTNER" not in role_names(partner):
        raise AppError("PARTNER_INVALID", "That user isn't a delivery partner.", 400)
    if not partner.is_approved:
        raise AppError("PARTNER_PENDING", "That partner hasn't been verified yet.", 400)
    return partner


@router.get("/admin/orders/{order_id}")
def admin_order_detail(
    order_id: int, user: User = Depends(require_permission("orders.view", "*")), db: Session = Depends(get_db)
):
    return ok(serialize_order(_admin_order(db, order_id), db))


@router.post("/admin/orders/{order_id}/approve")
def approve_order(
    order_id: int,
    request: Request,
    user: User = Depends(require_permission("orders.approve", "*")),
    db: Session = Depends(get_db),
):
    order = _admin_order(db, order_id)
    transition_order(db, order, "APPROVED", user, "Approved by admin")
    audit(db, request, user, "approve", "orders", order.id, {})
    db.commit()
    return ok(serialize_order(order, db))


@router.post("/admin/orders/{order_id}/reject")
def reject_order(
    order_id: int,
    payload: ReasonIn,
    request: Request,
    user: User = Depends(require_permission("orders.approve", "*")),
    db: Session = Depends(get_db),
):
    order = _admin_order(db, order_id)
    transition_order(db, order, "REJECTED", user, payload.reason or "Rejected by admin")
    order.cancel_reason = payload.reason
    audit(db, request, user, "reject", "orders", order.id, {"reason": payload.reason})
    db.commit()
    return ok(serialize_order(order, db))


@router.post("/admin/orders/{order_id}/assign")
def assign_order(
    order_id: int,
    payload: AssignIn,
    request: Request,
    user: User = Depends(require_permission("orders.assign", "*")),
    db: Session = Depends(get_db),
):
    order = _admin_order(db, order_id)
    partner = _partner(db, payload.partner_id)
    if order.status not in ("READY_FOR_PICKUP", "FAILED_DELIVERY", "ASSIGNED"):
        raise AppError(
            "ORDER_INVALID_STATE",
            "This order isn't ready for a delivery partner yet. Patience is a virtue.",
            409,
        )
    if order.status != "ASSIGNED":
        transition_order(db, order, "ASSIGNED", user, "Assigned by admin")
    assignment = assign_partner(db, order, partner, user)
    audit(db, request, user, "assign", "orders", order.id, {"partner_id": partner.id})
    db.commit()
    return ok({"order": serialize_order(order, db), "assignment": model_dict(assignment)})


@router.post("/admin/orders/{order_id}/reassign")
def reassign_order(
    order_id: int,
    payload: ReassignIn,
    request: Request,
    user: User = Depends(require_permission("orders.assign", "*")),
    db: Session = Depends(get_db),
):
    order = _admin_order(db, order_id)
    partner = _partner(db, payload.partner_id)
    if order.status not in ("ASSIGNED", "FAILED_DELIVERY", "READY_FOR_PICKUP"):
        raise AppError("ORDER_INVALID_STATE", None, 409)
    if order.status in ("FAILED_DELIVERY", "READY_FOR_PICKUP"):
        transition_order(db, order, "ASSIGNED", user, payload.reason or "Reassigned")
    assignment = assign_partner(db, order, partner, user)
    if order.delivery:
        order.delivery.status = "OFFERED"
        order.delivery.delivery_otp = None
    audit(db, request, user, "reassign", "orders", order.id, {"partner_id": partner.id, "reason": payload.reason})
    db.commit()
    return ok({"order": serialize_order(order, db), "assignment": model_dict(assignment)})


@router.post("/admin/orders/{order_id}/cancel")
def admin_cancel_order(
    order_id: int,
    payload: ReasonIn,
    request: Request,
    user: User = Depends(require_permission("orders.cancel", "*")),
    db: Session = Depends(get_db),
):
    order = _admin_order(db, order_id)
    if order.status in ("DELIVERED", "CANCELLED", "REJECTED"):
        raise AppError("ORDER_INVALID_STATE", None, 409)
    transition_order(db, order, "CANCELLED", user, payload.reason or "Cancelled by admin")
    order.cancel_reason = payload.reason
    if order.payment_method != "COD" and order.total_cents:
        create_refund(db, order, order.total_cents, payload.reason or "Admin cancellation", user)
    audit(db, request, user, "cancel", "orders", order.id, {"reason": payload.reason})
    db.commit()
    return ok(serialize_order(order, db))


@router.post("/admin/orders/{order_id}/refund")
def admin_refund(
    order_id: int,
    payload: RefundIn,
    request: Request,
    user: User = Depends(require_permission("refunds.manage", "*")),
    db: Session = Depends(get_db),
):
    order = _admin_order(db, order_id)
    amount = payload.amount_cents if payload.amount_cents is not None else order.total_cents
    if amount <= 0 or amount > order.total_cents:
        raise AppError("REFUND_INVALID", "Refund amount must fit inside the order total.", 400)
    refund = create_refund(db, order, amount, payload.reason or "Refund by admin", user)
    audit(db, request, user, "refund", "orders", order.id, {"amount_cents": amount, "reason": payload.reason})
    db.commit()
    return ok(model_dict(refund), 201)


# ---------------------------------------------------------------------------
# Verification / roles / users
# ---------------------------------------------------------------------------
USER_PROTECTED_COLUMNS = {
    "id",
    "public_id",
    "password_hash",
    "failed_attempts",
    "locked_until",
    "mfa_secret",
    "mfa_enabled",
    "deleted_at",
    "created_at",
    "updated_at",
}


def _review_verifications(
    db: Session,
    entity_type: str,
    user_id: int | None,
    approve: bool,
    note: str | None,
    reviewer_id: int,
) -> None:
    """Apply one decision to every pending row and keep a review reason."""
    if not user_id:
        return
    status = "APPROVED" if approve else "REJECTED"
    rows = (
        db.query(Verification)
        .filter(
            Verification.entity_type == entity_type,
            Verification.user_id == user_id,
            Verification.status == "PENDING",
        )
        .all()
    )
    if not rows:
        db.add(
            Verification(
                user_id=user_id,
                entity_type=entity_type,
                document_type="RESTAURANT_REGISTRATION" if entity_type == "RESTAURANT" else "IDENTITY_PROOF",
                status=status,
                note=note,
                reviewed_by=reviewer_id,
                reviewed_at=utcnow(),
                submitted_at=utcnow(),
            )
        )
        return
    for row in rows:
        row.status = status
        row.reviewed_by = reviewer_id
        row.reviewed_at = utcnow()
        if not note:
            continue
        # Delivery rows carry submission metadata in note; keep it alongside
        # the review reason instead of silently overwriting it.
        if entity_type == "DELIVERY" and row.note and row.note != note:
            row.note = f"{row.note} · Review: {note}"
        else:
            row.note = note


def _sync_generic_approval(
    db: Session, resource: str, row: Any, changes: dict[str, Any], reviewer_id: int
) -> None:
    """Keep entity status, account activation and verification rows consistent."""
    if resource == "restaurants" and "approval_status" in changes:
        approved = str(changes["approval_status"]).upper() == "APPROVED"
        if row.owner_user_id:
            owner = db.get(User, row.owner_user_id)
            if owner:
                owner.is_approved = approved
        _review_verifications(
            db, "RESTAURANT", row.owner_user_id, approved, changes.get("note") or None, reviewer_id
        )
    elif resource in {"users", "partners"} and "is_approved" in changes:
        if "DELIVERY_PARTNER" in role_names(row):
            approved = bool(changes["is_approved"])
            _review_verifications(
                db, "DELIVERY", row.id, approved, changes.get("note") or None, reviewer_id
            )
    elif resource == "verifications" and "status" in changes:
        approved = str(changes["status"]).upper() == "APPROVED"
        note = changes.get("note") or None
        if row.entity_type == "RESTAURANT" and row.user_id:
            restaurant = db.query(Restaurant).filter(Restaurant.owner_user_id == row.user_id).first()
            if restaurant:
                restaurant.approval_status = "APPROVED" if approved else "REJECTED"
                restaurant.verified_at = utcnow() if approved else None
            owner = db.get(User, row.user_id)
            if owner:
                owner.is_approved = approved
        elif row.entity_type == "DELIVERY" and row.user_id:
            partner = db.get(User, row.user_id)
            if partner:
                partner.is_approved = approved


@router.post("/admin/restaurants/{restaurant_id}/verify")
def verify_restaurant(
    restaurant_id: int,
    payload: VerifyIn,
    request: Request,
    user: User = Depends(require_permission("restaurants.manage", "*")),
    db: Session = Depends(get_db),
):
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise AppError("NOT_FOUND", "That restaurant isn't in the system.", 404)
    restaurant.approval_status = "APPROVED" if payload.approve else "REJECTED"
    restaurant.verified_at = utcnow() if payload.approve else None
    if restaurant.owner_user_id:
        owner = db.get(User, restaurant.owner_user_id)
        if owner:
            owner.is_approved = bool(payload.approve)
    _review_verifications(
        db, "RESTAURANT", restaurant.owner_user_id, bool(payload.approve), payload.note, user.id
    )
    audit(
        db,
        request,
        user,
        "verify",
        "restaurants",
        restaurant.id,
        {"approve": payload.approve, "note": payload.note},
    )
    db.commit()
    return ok(serialize_restaurant(restaurant, detailed=True))


@router.post("/admin/partners/{partner_id}/verify")
def verify_partner(
    partner_id: int,
    payload: VerifyIn,
    request: Request,
    user: User = Depends(require_permission("partners.manage", "*")),
    db: Session = Depends(get_db),
):
    partner = db.get(User, partner_id)
    if partner is None or "DELIVERY_PARTNER" not in role_names(partner):
        raise AppError("NOT_FOUND", "That delivery partner doesn't exist.", 404)
    partner.is_approved = bool(payload.approve)
    _review_verifications(
        db, "DELIVERY", partner.id, bool(payload.approve), payload.note, user.id
    )
    audit(
        db,
        request,
        user,
        "verify",
        "partners",
        partner.id,
        {"approve": payload.approve, "note": payload.note},
    )
    db.commit()
    return ok(serialize_user(partner, db))


def _is_owner(user: User) -> bool:
    return "OWNER" in role_names(user)


def _protected_role(role: Role) -> bool:
    return bool(role.is_system) or str(role.name).upper() in {"OWNER", "CEO"}


@router.post("/admin/roles")
def create_role(
    payload: RoleIn, request: Request, user: User = Depends(require_permission("roles.manage", "*")), db: Session = Depends(get_db)
):
    if str(payload.name).upper() in {"OWNER", "CEO"} and not _is_owner(user):
        raise AppError("FORBIDDEN", "Only the owner can create highest-authority roles.", 403)
    if db.query(Role).filter(Role.name == payload.name).first():
        raise AppError("ROLE_EXISTS", "That role already has a badge.", 409)
    role = Role(name=payload.name, description=payload.description, is_system=False)
    db.add(role)
    db.commit()
    audit(db, request, user, "create", "roles", role.id, payload.model_dump())
    db.commit()
    return ok(model_dict(role), 201)


@router.patch("/admin/roles/{role_id}")
def patch_role(
    role_id: int,
    payload: RolePatchIn,
    request: Request,
    user: User = Depends(require_permission("roles.manage", "*")),
    db: Session = Depends(get_db),
):
    role = db.get(Role, role_id)
    if role is None:
        raise AppError("NOT_FOUND", "That role isn't defined.", 404)
    if _protected_role(role) and not _is_owner(user):
        raise AppError("FORBIDDEN", "That role is protected by the owner.", 403)
    data = payload.model_dump(exclude_none=True)
    for key, value in data.items():
        setattr(role, key, value)
    audit(db, request, user, "update", "roles", role.id, data)
    db.commit()
    return ok(model_dict(role))


@router.post("/admin/roles/{role_id}/permissions")
def set_role_permissions(
    role_id: int,
    payload: RolePermissionsIn,
    request: Request,
    user: User = Depends(require_permission("roles.manage", "*")),
    db: Session = Depends(get_db),
):
    role = db.get(Role, role_id)
    if role is None:
        raise AppError("NOT_FOUND", "That role isn't defined.", 404)
    if _protected_role(role) and not _is_owner(user):
        raise AppError("FORBIDDEN", "That role's permissions are owner-controlled.", 403)
    wanted = set(payload.permission_codes)
    if "*" in wanted and not _is_owner(user):
        raise AppError("FORBIDDEN", "Only the owner can grant the wildcard permission.", 403)
    found = db.query(Permission).filter(Permission.code.in_(wanted)).all()
    missing = wanted - {permission.code for permission in found}
    if missing:
        raise AppError("PERMISSION_INVALID", f"Unknown permission(s): {', '.join(sorted(missing))}", 400)
    db.query(RolePermission).filter(RolePermission.role_id == role.id).delete()
    for permission in found:
        db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    audit(db, request, user, "set_permissions", "roles", role.id, {"codes": sorted(wanted)})
    db.commit()
    return ok({"role": model_dict(role), "permissions": sorted(wanted)})


@router.post("/admin/users/{user_id}/roles")
def set_user_roles(
    user_id: int,
    payload: UserRolesIn,
    request: Request,
    user: User = Depends(require_permission("roles.manage", "users.manage", "*")),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        raise AppError("NOT_FOUND", "That user doesn't exist.", 404)
    privileged = {"OWNER", "CEO"}
    if not _is_owner(user):
        if privileged.intersection(payload.role_codes):
            raise AppError("FORBIDDEN", "Only the owner can assign highest-authority roles.", 403)
        if any(link.role is not None and _protected_role(link.role) for link in target.user_roles):
            raise AppError("FORBIDDEN", "Only the owner can change protected roles.", 403)
    roles = db.query(Role).filter(Role.name.in_(payload.role_codes)).all()
    missing = set(payload.role_codes) - {role.name for role in roles}
    if missing:
        raise AppError("ROLE_INVALID", f"Unknown role(s): {', '.join(sorted(missing))}", 400)
    if payload.replace:
        db.query(UserRole).filter(UserRole.user_id == target.id).delete()
        for role in roles:
            db.add(UserRole(user_id=target.id, role_id=role.id, restaurant_id=payload.restaurant_id))
    else:
        for role in roles:
            scope = UserRole.restaurant_id.is_(payload.restaurant_id)
            exists = (
                db.query(UserRole)
                .filter(UserRole.user_id == target.id, UserRole.role_id == role.id, scope)
                .first()
            )
            if exists is None:
                db.add(UserRole(user_id=target.id, role_id=role.id, restaurant_id=payload.restaurant_id))
    audit(
        db,
        request,
        user,
        "replace_roles" if payload.replace else "assign_roles",
        "users",
        target.id,
        {"roles": payload.role_codes},
    )
    db.commit()
    return ok(serialize_user(target, db))


# ---------------------------------------------------------------------------
# Audit, restricted messages, maintenance, backups
# ---------------------------------------------------------------------------
@router.get("/admin/audit")
def list_audit(
    actor: str | None = None,
    entity: str | None = None,
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    user: User = Depends(require_permission("audit.view", "*")),
    db: Session = Depends(get_db),
):
    from app.models import AuditLog

    stmt = select(AuditLog)
    if actor:
        stmt = stmt.where(AuditLog.actor_username.like(f"%{actor}%"))
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if from_:
        try:
            stmt = stmt.where(AuditLog.created_at >= datetime.fromisoformat(from_))
        except ValueError:
            raise AppError("VALIDATION_ERROR", "Invalid from date.", 400)
    if to:
        try:
            stmt = stmt.where(AuditLog.created_at <= datetime.fromisoformat(to))
        except ValueError:
            raise AppError("VALIDATION_ERROR", "Invalid to date.", 400)
    rows = db.scalars(stmt.order_by(AuditLog.created_at.desc()).limit(500)).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.get("/admin/messages")
def admin_messages(
    order_id: int,
    reason: str,
    request: Request,
    user: User = Depends(require_explicit_permission("messages.read")),
    db: Session = Depends(get_db),
):
    if not reason.strip():
        raise AppError("REASON_REQUIRED", "Please give a reason for reading private messages.", 400)
    check_rate_limit(f"messages.read:{user.id}", 30, 300)
    from app.models import ChatMessage

    order = _admin_order(db, order_id)
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.order_id == order.id)
        .order_by(ChatMessage.id)
        .all()
    )
    audit(
        db,
        request,
        user,
        "read_messages",
        "orders",
        order.id,
        {"reason": reason, "order_public_id": order.public_id, "count": len(rows)},
    )
    db.commit()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1, "audited": True})


@router.post("/admin/maintenance")
def maintenance(
    payload: MaintenanceIn,
    request: Request,
    user: User = Depends(require_permission("maintenance.manage", "*")),
    db: Session = Depends(get_db),
):
    set_config(db, "maintenance.enabled", payload.enabled, user.id)
    if payload.message is not None:
        set_config(db, "maintenance.message", payload.message, user.id)
    audit(db, request, user, "maintenance", "configs", "maintenance.enabled", {"enabled": payload.enabled})
    db.commit()
    return ok({"enabled": payload.enabled, "message": get_config(db, "maintenance.message", "")})


def _sqlite_file() -> Path:
    url = settings.database_url
    if not url.startswith("sqlite:///") or url == "sqlite:///:memory:":
        raise AppError("BACKUP_UNSUPPORTED", "This database uses the logical JSON backup path.", 400)
    return Path(url[len("sqlite:///") :]).resolve()


def _logical_backup(db: Session) -> bytes:
    """Portable backup for PostgreSQL and other non-SQLite databases."""
    rows: dict[str, list[dict[str, Any]]] = {}
    for table in Base.metadata.sorted_tables:
        rows[table.name] = [dict(item) for item in db.execute(select(table)).mappings().all()]
    body = json.dumps({"version": 1, "tables": rows}, default=str, ensure_ascii=False).encode("utf-8")
    payload = {
        "version": 1,
        "checksum": hashlib.sha256(body).hexdigest(),
        "tables": rows,
    }
    return json.dumps(payload, default=str, ensure_ascii=False).encode("utf-8")


def _capture_history(db: Session) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Snapshot the records that must survive a restore."""
    audit_table = Base.metadata.tables["audit_logs"]
    backup_table = Base.metadata.tables["backups"]
    audits = [dict(item) for item in db.execute(audit_table.select()).mappings().all()]
    backups = [dict(item) for item in db.execute(backup_table.select()).mappings().all()]
    return audits, backups


def _restore_history_rows(
    db: Session,
    rows: list[dict[str, Any]],
    table_name: str,
) -> None:
    table = Base.metadata.tables[table_name]
    for item in rows:
        keys = [column == item[column.name] for column in table.primary_key.columns if column.name in item]
        if keys:
            db.execute(sql_delete(table).where(and_(*keys)))
        db.execute(table.insert().values(**item))
    db.commit()


@router.post("/admin/backups")
def create_backup(
    request: Request,
    user: User = Depends(require_permission("backups.manage", "*")),
    db: Session = Depends(get_db),
):
    is_sqlite = engine.dialect.name == "sqlite"
    if is_sqlite:
        source = _sqlite_file()
        if not source.exists():
            raise AppError("BACKUP_FAILED", "Database file is missing. Nothing to back up yet.", 500)
        handle, temp_name = tempfile.mkstemp(suffix=".db", dir=str(source.parent))
        os.close(handle)
        try:
            src = sqlite3.connect(str(source))
            dst = sqlite3.connect(temp_name)
            with dst:
                src.backup(dst)
            dst.close()
            src.close()
            data = Path(temp_name).read_bytes()
        except (sqlite3.Error, OSError):
            raise AppError("BACKUP_FAILED", "The backup chef dropped the database. Please try again.", 500, True)
        finally:
            Path(temp_name).unlink(missing_ok=True)
        suffix, content_type = ".db", "application/octet-stream"
    else:
        data = _logical_backup(db)
        suffix, content_type = ".json", "application/json"

    # save_bytes forces private storage for the backups folder, so PII never
    # lands in a public Blob URL.
    file_ref = save_bytes(data, "backups", suffix, content_type)
    row = Backup(
        file_path=file_ref,
        size_bytes=len(data),
        created_by=user.id,
        status="COMPLETED",
    )
    db.add(row)
    audit(db, request, user, "create", "backups", None, {"file": stored_file_name(file_ref)})
    db.commit()
    return ok(model_dict(row), 201)


def _restore_logical(
    data: bytes,
    preserved_audits: list[dict[str, Any]],
    preserved_backups: list[dict[str, Any]],
) -> None:
    payload = json.loads(data.decode("utf-8"))
    if payload.get("version") != 1:
        raise AppError("BACKUP_FAILED", "That backup version is not supported.", 400)
    tables = payload.get("tables") or {}
    if not isinstance(tables, dict):
        raise AppError("BACKUP_FAILED", "That backup file is not readable.", 400)
    body = json.dumps({"version": 1, "tables": tables}, default=str, ensure_ascii=False).encode("utf-8")
    expected = payload.get("checksum")
    if expected and expected != hashlib.sha256(body).hexdigest():
        raise AppError("BACKUP_FAILED", "That backup file failed its integrity check.", 400)
    is_sqlite = engine.dialect.name == "sqlite"
    with engine.begin() as conn:
        if is_sqlite:
            conn.execute(text("PRAGMA foreign_keys=OFF"))
        else:
            conn.execute(text("SET session_replication_role = replica"))
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
        for table in Base.metadata.sorted_tables:
            if table.name in {"audit_logs", "backups"}:
                continue
            records = tables.get(table.name) or []
            if records:
                conn.execute(table.insert(), records)
        _restore_history_rows_in_conn(conn, preserved_audits, "audit_logs")
        _restore_history_rows_in_conn(conn, preserved_backups, "backups")
        if is_sqlite:
            conn.execute(text("PRAGMA foreign_keys=ON"))
        else:
            conn.execute(text("SET session_replication_role = DEFAULT"))


def _restore_history_rows_in_conn(conn, rows: list[dict[str, Any]], table_name: str) -> None:
    table = Base.metadata.tables[table_name]
    for item in rows:
        keys = [column == item[column.name] for column in table.primary_key.columns if column.name in item]
        if keys:
            conn.execute(sql_delete(table).where(and_(*keys)))
        conn.execute(table.insert().values(**item))


def _restore_sqlite(
    data: bytes,
    preserved_audits: list[dict[str, Any]],
    preserved_backups: list[dict[str, Any]],
) -> None:
    source = _sqlite_file()
    stamp = utcnow().strftime("%Y%m%d-%H%M%S")
    safety = source.with_name(f"{source.name}-pre-restore-{stamp}.db")
    try:
        src = sqlite3.connect(str(source))
        dst = sqlite3.connect(str(safety))
        with dst:
            src.backup(dst)
        dst.close()
        src.close()
    except (sqlite3.Error, OSError):
        raise AppError("BACKUP_FAILED", "Could not make a safety copy before restoring.", 500)

    handle, temp_name = tempfile.mkstemp(suffix=".db", dir=str(source.parent))
    os.close(handle)
    try:
        Path(temp_name).write_bytes(data)
        probe = sqlite3.connect(temp_name)
        result = probe.execute("PRAGMA integrity_check").fetchone()
        probe.close()
        if not result or result[0] != "ok":
            raise AppError("BACKUP_FAILED", "That backup file is damaged. Nothing was changed.", 400)
        for sidecar in ("-wal", "-shm"):
            Path(str(source) + sidecar).unlink(missing_ok=True)
        os.replace(temp_name, source)
    except AppError:
        raise
    except OSError:
        raise AppError("BACKUP_FAILED", "Restore failed. Please use the test environment first.", 500)
    finally:
        Path(temp_name).unlink(missing_ok=True)

    with SessionLocal() as new_db:
        new_db.execute(text("PRAGMA foreign_keys=OFF"))
        _restore_history_rows(new_db, preserved_audits, "audit_logs")
        _restore_history_rows(new_db, preserved_backups, "backups")
        new_db.execute(text("PRAGMA foreign_keys=ON"))


@router.post("/admin/backups/{backup_id}/restore")
def restore_backup(
    backup_id: int,
    request: Request,
    user: User = Depends(require_permission("backups.manage", "*")),
    db: Session = Depends(get_db),
):
    row = db.get(Backup, backup_id)
    if row is None:
        raise AppError("NOT_FOUND", "That backup is not in the list.", 404)
    audit(db, request, user, "restore", "backups", backup_id, {"file": row.file_path})
    db.commit()
    preserved_audits, preserved_backups = _capture_history(db)
    db.close()
    engine.dispose()
    try:
        data = read_stored_file(row.file_path)
        if row.file_path.lower().endswith(".json") or engine.dialect.name != "sqlite":
            _restore_logical(data, preserved_audits, preserved_backups)
        else:
            _restore_sqlite(data, preserved_audits, preserved_backups)
        init_db()
    except AppError:
        raise
    except Exception:
        raise AppError("BACKUP_FAILED", "Restore failed. Please use the test environment first.", 500)
    return ok(
        {
            "restored": True,
            "preserved_audit_rows": len(preserved_audits),
            "preserved_backup_rows": len(preserved_backups),
        }
    )


# ---------------------------------------------------------------------------
# Audio assets
# ---------------------------------------------------------------------------
@router.post("/admin/audio")
def upload_audio(
    event_code: str = Form(...),
    name: str = Form(...),
    is_enabled: bool = Form(True),
    volume: int = Form(80),
    file: UploadFile = File(...),
    user: User = Depends(require_permission("audio.manage", "*")),
    db: Session = Depends(get_db),
):
    if not 0 <= volume <= 100:
        raise AppError("VALIDATION_ERROR", "Volume must be between 0 and 100.", 400)
    existing = db.query(AudioAsset).filter(AudioAsset.event_code == event_code).first()
    if existing:
        raise AppError("AUDIO_EXISTS", "That event already has a sound.", 409)
    path = save_upload(file, "audio", AUDIO_EXTS, "audio/")
    full_path = settings.upload_dir / path
    row = AudioAsset(
        event_code=event_code,
        name=name,
        file_path=path,
        mime=file.content_type or "audio/mpeg",
        size_bytes=full_path.stat().st_size,
        is_enabled=is_enabled,
        volume=volume,
    )
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)


@router.get("/admin/audio")
def list_audio(user: User = Depends(require_permission("audio.manage", "*")), db: Session = Depends(get_db)):
    rows = db.query(AudioAsset).order_by(AudioAsset.event_code).all()
    items = [{**model_dict(row), "url": public_path(row.file_path)} for row in rows]
    return ok({"items": items, "total": len(items), "page": 1})


@router.patch("/admin/audio/{audio_id}")
def patch_audio(
    audio_id: int,
    payload: AudioPatchIn,
    user: User = Depends(require_permission("audio.manage", "*")),
    db: Session = Depends(get_db),
):
    row = db.get(AudioAsset, audio_id)
    if row is None:
        raise AppError("NOT_FOUND", "That sound isn't in the library.", 404)
    for key, value in payload.model_dump(exclude_none=True).items():
        setattr(row, key, value)
    db.commit()
    return ok(model_dict(row))


@router.delete("/admin/audio/{audio_id}")
def delete_audio(
    audio_id: int, user: User = Depends(require_permission("audio.manage", "*")), db: Session = Depends(get_db)
):
    row = db.get(AudioAsset, audio_id)
    if row is None:
        raise AppError("NOT_FOUND", "That sound isn't in the library.", 404)
    db.delete(row)
    db.commit()
    return ok(None, 204)


# ---------------------------------------------------------------------------
# Explicit payment/refund lists and configs (plain values)
# ---------------------------------------------------------------------------
@router.get("/admin/payments")
def admin_payments(
    status: str | None = None,
    page: int = 1,
    limit: int = 20,
    user: User = Depends(require_permission("payments.view", "*")),
    db: Session = Depends(get_db),
):
    stmt = select(Payment)
    if status:
        stmt = stmt.where(Payment.status == status.upper())
    total = len(db.scalars(stmt).all())
    rows = db.scalars(stmt.order_by(Payment.created_at.desc()).offset((max(1, page) - 1) * limit).limit(min(100, limit))).all()
    return ok({"items": [model_dict(row) for row in rows], "total": total, "page": max(1, page)})


@router.get("/admin/refunds")
def admin_refunds(
    status: str | None = None,
    page: int = 1,
    limit: int = 20,
    user: User = Depends(require_permission("refunds.manage", "*")),
    db: Session = Depends(get_db),
):
    stmt = select(Refund)
    if status:
        stmt = stmt.where(Refund.status == status.upper())
    total = len(db.scalars(stmt).all())
    rows = db.scalars(stmt.order_by(Refund.created_at.desc()).offset((max(1, page) - 1) * limit).limit(min(100, limit))).all()
    return ok({"items": [model_dict(row) for row in rows], "total": total, "page": max(1, page)})


@router.get("/admin/configs")
def admin_configs(user: User = Depends(require_permission("config.manage", "*")), db: Session = Depends(get_db)):
    rows = db.query(Config).order_by(Config.key).all()
    return ok({"items": [serialize_config(row) for row in rows], "total": len(rows), "page": 1})


@router.patch("/admin/configs/{key:path}")
def patch_config(
    key: str,
    payload: ConfigPatchIn,
    request: Request,
    user: User = Depends(require_permission("config.manage", "*")),
    db: Session = Depends(get_db),
):
    extras = payload.model_dump(exclude={"value"}, exclude_none=True)
    value = payload.value if "value" in payload.model_fields_set else extras
    row = set_config(db, key, value, user.id)
    audit(db, request, user, "update", "configs", key, {"value": value})
    db.commit()
    return ok(serialize_config(row))


@router.post("/admin/users/{user_id}/process-deletion")
def process_deletion(
    user_id: int,
    request: Request,
    user: User = Depends(require_permission("users.manage", "*")),
    db: Session = Depends(get_db),
):
    """Anonymize a user who requested deletion; historical orders are retained."""
    target = db.get(User, user_id)
    if target is None:
        raise AppError("NOT_FOUND", "That user doesn't exist.", 404)
    if target.deletion_requested_at is None:
        raise AppError("VALIDATION_ERROR", "This user has not requested deletion.", 400)
    marker = (target.public_id or str(target.id))[:12]
    target.username = f"deleted-{marker}"
    target.email = None
    target.phone = None
    target.full_name = "Deleted account"
    target.avatar_url = None
    target.password_hash = hash_password(secrets.token_urlsafe(32))
    target.is_active = False
    target.deleted_at = utcnow()
    audit(db, request, user, "process_deletion", "users", target.id, {"requested_at": str(target.deletion_requested_at)})
    db.commit()
    return ok({"processed": True, "user_id": target.id})


# ---------------------------------------------------------------------------
# Restaurant-specific validation for the generic admin editor
# ---------------------------------------------------------------------------
_RESTAURANT_STRING_LIMITS = {
    "name": 200, "slug": 200, "phone": 40, "email": 255,
    "address_line": 400, "city": 120, "pincode": 20,
    "logo_url": 500, "banner_url": 500,
}


def _positive_int(value: Any, label: str) -> int:
    if value is None or value == "" or isinstance(value, bool):
        raise AppError("VALIDATION_ERROR", f"{label} must be a whole number greater than 0.", 400)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise AppError("VALIDATION_ERROR", f"{label} must be a whole number greater than 0.", 400)
    if not math.isfinite(number) or not number.is_integer() or number <= 0:
        raise AppError("VALIDATION_ERROR", f"{label} must be a whole number greater than 0.", 400)
    return int(number)


def _optional_float(value: Any, label: str, low: float, high: float) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise AppError("VALIDATION_ERROR", f"{label} must be a valid number.", 400)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise AppError("VALIDATION_ERROR", f"{label} must be a valid number.", 400)
    if not math.isfinite(number) or number < low or number > high:
        raise AppError("VALIDATION_ERROR", f"{label} must be between {low} and {high}.", 400)
    return number


def _validate_restaurant_payload(
    db: Session,
    data: dict[str, Any],
    *,
    creating: bool = False,
    item_id: Any = None,
) -> dict[str, Any]:
    """Validate and normalise values written by the admin restaurant form."""
    clean = dict(data)
    for key, limit in _RESTAURANT_STRING_LIMITS.items():
        if key not in clean or clean[key] is None:
            continue
        if not isinstance(clean[key], str):
            raise AppError("VALIDATION_ERROR", f"{key.replace('_', ' ').title()} must be text.", 400)
        clean[key] = clean[key].strip()
        if len(clean[key]) > limit:
            raise AppError("VALIDATION_ERROR", f"{key.replace('_', ' ').title()} is too long.", 400)
    if "name" in clean or creating:
        if not str(clean.get("name") or "").strip():
            raise AppError("VALIDATION_ERROR", "Restaurant name is required.", 400)
    if clean.get("email"):
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", clean["email"]):
            raise AppError("VALIDATION_ERROR", "Enter a valid email address.", 400)
    for key in ("prep_time_min", "capacity"):
        if key in clean:
            clean[key] = _positive_int(clean[key], key.replace("_", " ").title())
    if "latitude" in clean:
        clean["latitude"] = _optional_float(clean["latitude"], "Latitude", -90, 90)
    if "longitude" in clean:
        clean["longitude"] = _optional_float(clean["longitude"], "Longitude", -180, 180)
    if "geo_accuracy_m" in clean:
        clean["geo_accuracy_m"] = _optional_float(clean["geo_accuracy_m"], "Location accuracy", 0, 10000)
    if creating or "slug" in clean:
        base = (clean.get("slug") or slugify(str(clean.get("name") or "restaurant")))[:200]
        if not base:
            base = "restaurant"
        candidate = base
        suffix = 1
        while True:
            query = db.query(Restaurant.id).filter(Restaurant.slug == candidate)
            if item_id is not None:
                query = query.filter(Restaurant.id != item_id)
            if query.first() is None:
                break
            tail = f"-{suffix}"
            candidate = base[: 200 - len(tail)] + tail
            suffix += 1
        clean["slug"] = candidate
    return clean


# ---------------------------------------------------------------------------
# Generic CRUD for all other admin resources (declared last on purpose)
# ---------------------------------------------------------------------------
@router.get("/admin/{resource}")
def admin_list(
    resource: str,
    request: Request,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    model, _, _ = _resource(resource, user)
    stmt = select(model)
    if resource == "partners":
        stmt = stmt.join(UserRole, UserRole.user_id == User.id).join(Role, UserRole.role_id == Role.id).where(
            Role.name == "DELIVERY_PARTNER"
        )
    for key, value in request.query_params.items():
        if key in ("page", "limit", "from", "to", "created_from", "created_to"):
            continue
        if hasattr(model, key):
            stmt = stmt.where(getattr(model, key) == value)
    if resource == "orders" and hasattr(model, "created_at"):
        for param in ("created_from", "from"):
            raw = request.query_params.get(param)
            if raw:
                try:
                    start = datetime.combine(date.fromisoformat(raw), datetime.min.time())
                except ValueError:
                    raise AppError("VALIDATION_ERROR", "Invalid start date.", 400)
                stmt = stmt.where(model.created_at >= start)
                break
        for param in ("created_to", "to"):
            raw = request.query_params.get(param)
            if raw:
                try:
                    end = datetime.combine(date.fromisoformat(raw), datetime.max.time())
                except ValueError:
                    raise AppError("VALIDATION_ERROR", "Invalid end date.", 400)
                stmt = stmt.where(model.created_at <= end)
                break
    if hasattr(model, "created_at"):
        stmt = stmt.order_by(model.created_at.desc(), model.id.desc())
    elif hasattr(model, "id"):
        stmt = stmt.order_by(model.id.desc())
    scoped = _scoped_restaurant_ids(user)
    if scoped is not None:
        if resource == "restaurants":
            stmt = stmt.where(Restaurant.id.in_(scoped))
        elif resource == "orders":
            stmt = stmt.where(Order.restaurant_id.in_(scoped))
        elif resource == "staff":
            stmt = stmt.where(Staff.restaurant_id.in_(scoped))
    try:
        page = max(1, int(request.query_params.get("page", 1)))
        limit = min(100, max(1, int(request.query_params.get("limit", 20))))
    except ValueError:
        raise AppError("VALIDATION_ERROR", "page and limit must be numbers.", 400)
    total = len(db.scalars(stmt).unique().all())
    rows = db.scalars(stmt.offset((page - 1) * limit).limit(limit)).unique().all()
    return ok({"items": [_serialize(db, resource, row) for row in rows], "total": total, "page": page})


@router.get("/admin/{resource}/{item_id}")
def admin_get(resource: str, item_id: Any, user: CurrentUser, db: Session = Depends(get_db)):
    model, _, _ = _resource(resource, user)
    lookup = model.key if resource == "configs" else model.id
    row = db.get(model, item_id)
    if row is None:
        raise AppError("NOT_FOUND", "That item isn't in the system.", 404)
    del lookup
    _assert_row_in_scope(resource, row, user)
    return ok(_serialize(db, resource, row))


@router.post("/admin/{resource}")
def admin_create(
    resource: str,
    request: Request,
    user: CurrentUser,
    payload: dict[str, Any] = Body(default_factory=dict),
    db: Session = Depends(get_db),
):
    model, _, _ = _resource(resource, user, write=True)
    if resource in NON_CREATABLE:
        raise AppError("CREATE_NOT_ALLOWED", "This resource is created through its own workflow.", 405)
    allowed = {column.name for column in model.__table__.columns} - WORKFLOW_PROTECTED.get(resource, set())
    data: dict[str, Any] = dict(payload)
    if resource in {"users", "partners"}:
        password = data.pop("password", None)
        if password:
            data["password_hash"] = hash_password(password)
        if data.get("username"):
            data["username"] = str(data["username"]).strip().lower()
        if data.get("email"):
            data["email"] = str(data["email"]).strip().lower()
        data = {key: value for key, value in data.items() if key not in USER_PROTECTED_COLUMNS}
    if resource == "users":
        data.setdefault("public_id", __import__("uuid").uuid4().hex)
    if resource == "configs":
        key = data.pop("key", None)
        value = data.pop("value", None)
        if not key:
            raise AppError("VALIDATION_ERROR", "A config key is required.", 400)
        data["key"] = key
        data["value_json"] = json.dumps(value, ensure_ascii=False, default=str)
    if resource == "restaurants":
        data = _validate_restaurant_payload(db, data, creating=True)
    data = {key: value for key, value in data.items() if key in allowed and key != "id"}
    obj = model(**data)
    try:
        db.add(obj)
        db.flush()
    except Exception:
        db.rollback()
        raise AppError("VALIDATION_ERROR", "Some required fields are missing or invalid.", 400)
    audit(db, request, user, "create", resource, getattr(obj, "key", obj.id), data)
    db.commit()
    return ok(_serialize(db, resource, obj), 201)


@router.patch("/admin/{resource}/{item_id}")
def admin_patch(
    resource: str,
    item_id: Any,
    request: Request,
    user: CurrentUser,
    payload: dict[str, Any] = Body(default_factory=dict),
    db: Session = Depends(get_db),
):
    model, _, _ = _resource(resource, user, write=True)
    row = db.get(model, item_id)
    if row is None:
        raise AppError("NOT_FOUND", "That item isn't in the system.", 404)
    _assert_row_in_scope(resource, row, user)
    allowed = {column.name for column in model.__table__.columns} - WORKFLOW_PROTECTED.get(resource, set())
    protected = USER_PROTECTED_COLUMNS if resource in {"users", "partners"} else set()
    changes: dict[str, Any] = {}
    for key, value in payload.items():
        if key == "password" and resource in {"users", "partners"}:
            changes["password_hash"] = hash_password(str(value))
        elif key == "value" and resource == "configs":
            changes["value_json"] = json.dumps(value, ensure_ascii=False, default=str)
        elif key in allowed and key not in ("id", "key") and key not in protected:
            changes[key] = value
    if resource in {"users", "partners"}:
        if changes.get("username"):
            changes["username"] = str(changes["username"]).strip().lower()
        if changes.get("email"):
            changes["email"] = str(changes["email"]).strip().lower()
    if resource == "restaurants":
        changes = _validate_restaurant_payload(db, changes, item_id=row.id)
    for key, value in changes.items():
        setattr(row, key, value)
    _sync_generic_approval(db, resource, row, changes, user.id)
    audit(db, request, user, "update", resource, item_id, changes)
    db.commit()
    return ok(_serialize(db, resource, row))


@router.delete("/admin/{resource}/{item_id}")
def admin_delete(
    resource: str,
    item_id: Any,
    request: Request,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    model, _, _ = _resource(resource, user, write=True)
    if resource in NON_DELETABLE:
        raise AppError("DELETE_NOT_ALLOWED", "This record is part of history and cannot be deleted.", 405)
    row = db.get(model, item_id)
    if row is None:
        raise AppError("NOT_FOUND", "That item isn't in the system.", 404)
    _assert_row_in_scope(resource, row, user)
    if resource == "roles" and isinstance(row, Role) and _protected_role(row):
        raise AppError("FORBIDDEN", "System roles such as OWNER cannot be deleted.", 403)
    if resource == "users":
        row.deleted_at = utcnow()
        row.is_active = False
    else:
        # Core DELETE relies on the FK ON DELETE rules instead of ORM
        # relationship cascades, so linked rows (roles, permissions, etc.)
        # are removed cleanly. Historical snapshots stay intact.
        pk_column = model.key if resource == "configs" else model.id
        db.execute(sql_delete(model).where(pk_column == item_id))
        db.expunge(row)
    audit(db, request, user, "delete", resource, item_id, {})
    db.commit()
    return ok(None, 204)
