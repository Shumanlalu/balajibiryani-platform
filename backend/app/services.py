"""Shared business logic: config, pricing, notifications, order state machine."""
from __future__ import annotations

import json
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import default_configs
from app.errors import AppError, config_value
from app.models import (
    AuditLog,
    Config,
    Coupon,
    Delivery,
    DeliveryAssignment,
    Item,
    Notification,
    Order,
    OrderEvent,
    Payout,
    Refund,
    Restaurant,
    User,
    Verification,
)
from app.security import effective_permissions, primary_role, role_names

# NOTE: utcnow is re-exported from models for all service helpers.
from app.models import utcnow  # noqa: E402


# ---------------------------------------------------------------------------
# JSON / serialization helpers
# ---------------------------------------------------------------------------
def jloads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def jdumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def model_dict(obj: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    exclude = exclude or set()
    result: dict[str, Any] = {}
    for column in obj.__table__.columns:
        name = column.name
        if name in exclude:
            continue
        value = getattr(obj, name)
        if isinstance(value, datetime):
            value = iso(value)
        elif isinstance(value, Decimal):
            value = float(value)
        elif name.endswith("_json") and isinstance(value, str):
            value = jloads(value, {})
        result[name] = value
    return result


def serialize_user(user: User, db: Session | None = None) -> dict[str, Any]:
    data = model_dict(
        user,
        exclude={
            "password_hash",
            "mfa_secret",
            "preferences_json",
            "failed_attempts",
            "locked_until",
        },
    )
    data["roles"] = sorted(role_names(user))
    if db is not None:
        data["permissions"] = sorted(effective_permissions(user))
        data["restaurant_ids"] = [
            link.restaurant_id for link in user.user_roles if link.restaurant_id is not None
        ]
    else:
        data["permissions"] = []
    return data


def serialize_restaurant(restaurant: Restaurant, detailed: bool = False) -> dict[str, Any]:
    data = model_dict(restaurant)
    if detailed:
        data["hours"] = [model_dict(row, {"restaurant_id"}) for row in restaurant.hours]
        data["holidays"] = [model_dict(row, {"restaurant_id"}) for row in restaurant.holidays]
    return data


def serialize_coupon(coupon: Coupon) -> dict[str, Any]:
    data = model_dict(coupon)
    data["value"] = float(coupon.value)
    return data


def serialize_order(order: Order, db: Session, include_items: bool = True) -> dict[str, Any]:
    data = model_dict(order)
    data["public_id"] = order.public_id
    if include_items:
        data["items"] = [model_dict(line) for line in order.items]
    data["events"] = [
        {
            "id": event.id,
            "from_status": event.from_status,
            "to_status": event.to_status,
            "actor_id": event.actor_id,
            "actor_role": event.actor_role,
            "note": event.note,
            "created_at": iso(event.created_at),
        }
        for event in order.events
    ]
    if order.delivery is not None:
        delivery = model_dict(order.delivery, {"pickup_otp", "delivery_otp"})
        delivery["has_pickup_otp"] = bool(order.delivery.pickup_otp)
        delivery["has_delivery_otp"] = bool(order.delivery.delivery_otp)
        data["delivery"] = delivery
    return data


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def get_config(db: Session, key: str, default: Any = None) -> Any:
    if default is None:
        default = default_configs().get(key)
    return config_value(db, key, default)


def set_config(db: Session, key: str, value: Any, updated_by: int | None = None) -> Config:
    row = db.get(Config, key)
    if row is None:
        row = Config(key=key, value_json=jdumps(value), description=f"Setting {key}", updated_by=updated_by)
        db.add(row)
    else:
        row.value_json = jdumps(value)
        row.updated_by = updated_by
    db.commit()
    return row


def serialize_config(row: Config) -> dict[str, Any]:
    return {
        "key": row.key,
        "value": jloads(row.value_json, None),
        "description": row.description,
        "updated_by": row.updated_by,
        "updated_at": iso(row.updated_at),
    }


# ---------------------------------------------------------------------------
# Notifications / audit
# ---------------------------------------------------------------------------
def notify(
    db: Session,
    user_id: int | None,
    title: str,
    body: str,
    kind: str = "general",
    data: dict[str, Any] | None = None,
) -> Notification | None:
    if not get_config(db, "notifications.enabled", True):
        return None
    if user_id is None:
        return None
    row = Notification(
        user_id=user_id,
        title=title,
        body=body,
        type=kind,
        data_json=jdumps(data or {}),
        is_read=False,
    )
    db.add(row)
    db.flush()
    return row


def audit(
    db: Session,
    request: Request | None,
    actor: User | None,
    action: str,
    entity: str,
    entity_id: Any = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    row = AuditLog(
        actor_id=actor.id if actor else None,
        actor_username=actor.username if actor else "system",
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        details_json=jdumps(details or {}),
        ip=request.client.host if request and request.client else None,
    )
    db.add(row)
    db.flush()
    return row


def notify_order_participants(
    db: Session, order: Order, title: str, body: str, kind: str = "order", data: dict | None = None
) -> None:
    notify(db, order.user_id, title, body, kind, data)
    if order.restaurant_id:
        restaurant = db.get(Restaurant, order.restaurant_id)
        if restaurant:
            notify(db, restaurant.owner_user_id, title, body, kind, data)
    if order.delivery and order.delivery.partner_id:
        notify(db, order.delivery.partner_id, title, body, kind, data)


# ---------------------------------------------------------------------------
# Orders: pricing, coupons, availability
# ---------------------------------------------------------------------------
def option_ids_for_line(item: Item, options: list[int]) -> list[Any]:
    """Validate option IDs against the item's groups and return priced snapshot rows."""
    groups = {group.id: group for group in item.groups}
    allowed: dict[int, Any] = {}
    for group in item.groups:
        for option in group.options:
            allowed[option.id] = option
    if len(set(options)) != len(options):
        raise AppError("INVALID_OPTIONS", "The same topping twice? The chef is confused.", 400)
    for option_id in options:
        if option_id not in allowed:
            raise AppError("INVALID_OPTIONS", "One of those add-ons is not on the menu.", 400)
        if not allowed[option_id].is_available:
            raise AppError("INVALID_OPTIONS", "An add-on just sold out. Please pick another.", 400)
    for group in groups.values():
        chosen = [option_id for option_id in options if allowed[option_id].group_id == group.id]
        if group.is_required and len(chosen) < group.min_select:
            raise AppError(
                "INVALID_OPTIONS",
                f"Please choose at least {group.min_select} from {group.name}.",
                400,
            )
        if len(chosen) > group.max_select:
            raise AppError(
                "INVALID_OPTIONS", f"Too many choices in {group.name}. Less is more.", 400
            )
    return [
        {"id": allowed[oid].id, "name": allowed[oid].name, "price_cents": allowed[oid].price_cents}
        for oid in options
    ]


def build_order_line(db: Session, item_id: int, quantity: int, options: list[int], note: str | None = None) -> dict:
    if quantity < 1 or quantity > 50:
        raise AppError("INVALID_QUANTITY", "Please choose between 1 and 50 of any item.", 400)
    item = db.get(Item, item_id)
    if item is None or not item.is_available:
        raise AppError("ITEM_UNAVAILABLE", "That dish is taking a nap. Try another.", 400)
    if item.track_stock and item.stock_qty < quantity:
        raise AppError("OUT_OF_STOCK", "That dish just ran out. The chef sends their regrets.", 400)
    option_snapshot = option_ids_for_line(item, options)
    unit = item.price_cents + sum(opt["price_cents"] for opt in option_snapshot)
    return {
        "item_id": item.id,
        "name_snapshot": item.name,
        "image_url": item.image_url,
        "unit_price_cents": unit,
        "base_price_cents": item.price_cents,
        "options_json": option_snapshot,
        "quantity": quantity,
        "line_total_cents": unit * quantity,
        "note": note,
    }


def validate_coupon(
    db: Session, code: str | None, restaurant_id: int, subtotal_cents: int
) -> tuple[Coupon | None, int, str | None]:
    if not code:
        return None, 0, None
    coupon = db.query(Coupon).filter(func.upper(Coupon.code) == code.upper()).first()
    if coupon is None or not coupon.is_active:
        return None, 0, "This coupon has left the building."
    now = utcnow()
    if coupon.valid_from and coupon.valid_from > now:
        return None, 0, "This coupon has not started its shift yet."
    if coupon.valid_to and coupon.valid_to < now:
        return None, 0, "This coupon expired. Time flies when you're eating."
    if coupon.applicable_restaurant_id not in (None, restaurant_id):
        return None, 0, "This coupon is for a different restaurant."
    if subtotal_cents < coupon.min_order_cents:
        return None, 0, f"Add {coupon.min_order_cents - subtotal_cents} paise more to use this coupon."
    if coupon.usage_limit is not None and coupon.used_count >= coupon.usage_limit:
        return None, 0, "All slots for this coupon are gone."
    value = Decimal(str(coupon.value))
    if coupon.type == "PERCENT":
        discount = (Decimal(subtotal_cents) * value / Decimal(100)).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    elif coupon.type == "FIXED":
        discount = (value * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    else:
        return None, 0, "This coupon has an unknown recipe."
    discount = min(int(discount), subtotal_cents)
    if coupon.max_discount_cents is not None:
        discount = min(discount, coupon.max_discount_cents)
    return coupon, discount, None


def price_order(
    db: Session,
    restaurant_id: int,
    lines: list[dict],
    coupon_code: str | None = None,
) -> dict[str, Any]:
    subtotal = sum(line["line_total_cents"] for line in lines)
    coupon, discount, reason = validate_coupon(db, coupon_code, restaurant_id, subtotal)
    if reason:
        raise AppError("COUPON_INVALID", reason, 400)
    delivery_fee = int(get_config(db, "fees.delivery_cents", 3000))
    service_fee = int(get_config(db, "fees.service_cents", 1500))
    tax_percent = Decimal(str(get_config(db, "fees.tax_percent", 5)))
    taxable = subtotal - discount
    tax = int((Decimal(taxable) * tax_percent / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    total = max(0, taxable + delivery_fee + service_fee + tax)
    return {
        "restaurant_id": restaurant_id,
        "items": lines,
        "subtotal_cents": subtotal,
        "discount_cents": discount,
        "delivery_fee_cents": delivery_fee,
        "service_fee_cents": service_fee,
        "tax_cents": tax,
        "total_cents": total,
        "coupon_code": coupon.code if coupon else None,
        "coupon_id": coupon.id if coupon else None,
    }


def check_restaurant_accepting_orders(db: Session, restaurant: Restaurant) -> None:
    if restaurant.approval_status != "APPROVED":
        raise AppError("RESTAURANT_NOT_APPROVED", "This kitchen is still getting its licence.", 403)
    if not restaurant.is_open or restaurant.is_paused:
        raise AppError("RESTAURANT_CLOSED", "The kitchen lights are off. Even chefs need sleep!", 409)
    if restaurant.busy_mode:
        raise AppError("RESTAURANT_BUSY", "This kitchen is swamped. Try again in a bit!", 409)
    today = utcnow().date().isoformat()
    if any(holiday.date == today for holiday in restaurant.holidays):
        raise AppError("RESTAURANT_CLOSED", "It's a holiday at this restaurant. No orders today!", 409)
    now = utcnow()
    now_minutes = now.hour * 60 + now.minute
    day = (now.weekday() + 1) % 7  # 0=Sunday to match SPEC's 0-6
    hours = next((h for h in restaurant.hours if h.day_of_week == day), None)
    if hours is None:
        hours = next((h for h in restaurant.hours if h.day_of_week == 0), None)
    if hours:
        if hours.is_closed:
            raise AppError("RESTAURANT_CLOSED", "The shutters are down today. Try tomorrow!", 409)
        try:
            open_h, open_m = (int(part) for part in hours.open_time.split(":")[:2])
            close_h, close_m = (int(part) for part in hours.close_time.split(":")[:2])
        except (ValueError, AttributeError):
            open_h, open_m, close_h, close_m = 0, 0, 23, 59
        start, end = open_h * 60 + open_m, close_h * 60 + close_m
        if not (start <= now_minutes <= end):
            raise AppError("RESTAURANT_CLOSED", "The kitchen lights are off. Even chefs need sleep!", 409)
    active = db.scalar(
        select(func.count(Order.id)).where(
            Order.restaurant_id == restaurant.id,
            Order.status.in_(["PENDING_APPROVAL", "APPROVED", "PREPARING", "READY_FOR_PICKUP"]),
            Order.created_at >= (now - timedelta(days=1)),
        )
    )
    if active is not None and active >= restaurant.capacity:
        raise AppError("RESTAURANT_AT_CAPACITY", "Too many orders in the queue. Please try again shortly.", 409)


def initial_order_status(db: Session, total_cents: int) -> str:
    if not get_config(db, "orders.approval_required", True):
        return "APPROVED"
    threshold = int(get_config(db, "orders.auto_approve_below_cents", 0) or 0)
    if threshold and total_cents < threshold:
        return "APPROVED"
    return "PENDING_APPROVAL"


# ---------------------------------------------------------------------------
# Order state machine
# ---------------------------------------------------------------------------
TRANSITIONS: dict[str, set[str]] = {
    "PENDING_APPROVAL": {"APPROVED", "REJECTED", "CANCELLED"},
    "APPROVED": {"PREPARING", "CANCELLED"},
    "PREPARING": {"READY_FOR_PICKUP", "CANCELLED"},
    "READY_FOR_PICKUP": {"ASSIGNED", "CANCELLED"},
    "ASSIGNED": {"PICKED_UP", "FAILED_DELIVERY", "CANCELLED"},
    "PICKED_UP": {"DELIVERED", "FAILED_DELIVERY"},
    "FAILED_DELIVERY": {"ASSIGNED", "CANCELLED"},
}
TERMINAL = {"DELIVERED", "REJECTED", "CANCELLED"}


def transition_order(
    db: Session,
    order: Order,
    to_status: str,
    actor: User | None = None,
    note: str | None = None,
) -> OrderEvent:
    from_status = order.status
    if to_status not in TRANSITIONS.get(from_status, set()):
        raise AppError(
            "ORDER_INVALID_STATE",
            None,
            409,
        )
    order.status = to_status
    if to_status == "APPROVED":
        order.approved_at = utcnow()
    if to_status == "REJECTED":
        order.rejected_at = utcnow()
    event = OrderEvent(
        order_id=order.id,
        from_status=from_status,
        to_status=to_status,
        actor_id=actor.id if actor else None,
        actor_role=primary_role(actor) if actor else "system",
        note=note,
    )
    db.add(event)
    db.flush()
    notify_order_participants(
        db,
        order,
        "Order update",
        f"Order {order.public_id} is now {to_status.replace('_', ' ').lower()}.",
        "order_status",
        {"order_id": order.id, "status": to_status},
    )
    db.commit()
    return event


def create_refund(
    db: Session,
    order: Order,
    amount_cents: int,
    reason: str,
    actor: User | None,
    status: str = "COMPLETED",
) -> Refund:
    payment = next((p for p in order.payments if p.status in ("PAID", "PENDING")), None)
    already = (
        db.query(func.coalesce(func.sum(Refund.amount_cents), 0))
        .filter(Refund.order_id == order.id, Refund.status == "COMPLETED")
        .scalar()
        or 0
    )
    refundable = (payment.amount_cents if payment is not None else order.total_cents) - int(already)
    amount = min(max(0, int(amount_cents)), max(0, refundable))
    if amount <= 0:
        raise AppError("REFUND_EXCEEDED", "This order has already been fully refunded.", 409)
    refund = Refund(
        order_id=order.id,
        payment_id=payment.id if payment else None,
        amount_cents=amount,
        status=status,
        reason=reason,
        reference=f"RFD-{secrets.token_hex(5).upper()}",
        created_by=actor.id if actor else None,
    )
    db.add(refund)
    if payment is not None and status == "COMPLETED":
        new_status = "REFUNDED" if amount >= refundable else "PARTIALLY_REFUNDED"
        payment.status = new_status
        order.payment_status = new_status.lower()
    db.flush()
    return refund


def create_payout(db: Session, partner_id: int | None, amount_cents: int, order_id: int) -> None:
    if partner_id is None:
        return
    now = utcnow()
    db.add(
        Payout(
            entity_type="DELIVERY",
            entity_id=partner_id,
            period_start=now - timedelta(days=1),
            period_end=now,
            amount_cents=int(amount_cents),
            status="PENDING",
            reference=f"DLV-{order_id}",
        )
    )
    db.flush()


def assign_partner(db: Session, order: Order, partner: User, actor: User | None) -> DeliveryAssignment:
    delivery = order.delivery
    if delivery is None:
        delivery = Delivery(order_id=order.id, status="OFFERED", proof_json="{}")
        db.add(delivery)
        db.flush()
    if delivery.status in ("PICKED_UP", "DELIVERED"):
        raise AppError("ORDER_INVALID_STATE", None, 409)
    for old in (
        db.query(DeliveryAssignment)
        .filter(DeliveryAssignment.order_id == order.id, DeliveryAssignment.status == "OFFERED")
        .all()
    ):
        old.status = "REASSIGNED"
    assignment = DeliveryAssignment(
        order_id=order.id,
        partner_id=partner.id,
        assigned_by=actor.id if actor else None,
        status="OFFERED",
    )
    db.add(assignment)
    delivery.partner_id = partner.id
    delivery.status = "OFFERED"
    delivery.pickup_otp = f"{secrets.randbelow(1000000):06d}"
    delivery.delivery_otp = None
    delivery.proof_json = "{}"
    db.flush()
    notify(
        db,
        partner.id,
        "New delivery offer",
        f"Order {order.public_id} is waiting for you.",
        "delivery",
        {"order_id": order.id, "assignment_id": assignment.id},
    )
    if order.restaurant_id:
        restaurant = db.get(Restaurant, order.restaurant_id)
        if restaurant:
            notify(
                db,
                restaurant.owner_user_id,
                "Pickup OTP ready",
                f"Share pickup OTP {delivery.pickup_otp} with the partner for {order.public_id}.",
                "delivery",
                {"order_id": order.id, "pickup_otp": delivery.pickup_otp},
            )
    db.commit()
    return assignment


def ticket_number(db: Session) -> str:
    count = db.scalar(select(func.count(SupportTicket.id))) or 0  # type: ignore[name-defined]
    return f"TK-{utcnow().strftime('%Y%m%d')}-{count + 1:04d}"


def slugify(name: str) -> str:
    base = "".join(ch.lower() if ch.isalnum() else "-" for ch in name).strip("-")
    while "--" in base:
        base = base.replace("--", "-")
    return base or "restaurant"


def ensure_verification_for_owner(
    db: Session,
    user: User,
    entity_type: str,
    document_type: str,
    documents: list[str] | None = None,
    note: str | None = None,
) -> Verification:
    """Create or update one PENDING application row so the admin queue sees it.

    Registration and the later document-submission endpoints call this with the
    same entity_type; a resubmission updates the existing pending row instead of
    creating a duplicate. Rejected/approved rows are intentionally left alone so
    a new submission starts a fresh review.
    """
    clean_documents = [value for value in (documents or []) if value]
    row = (
        db.query(Verification)
        .filter(
            Verification.user_id == user.id,
            Verification.entity_type == entity_type,
            Verification.status == "PENDING",
        )
        .order_by(Verification.id.desc())
        .first()
    )
    if row is None:
        row = Verification(
            user_id=user.id,
            entity_type=entity_type,
            document_type=document_type,
            document_path=",".join(clean_documents) or None,
            status="PENDING",
            note=note,
            submitted_at=utcnow(),
        )
        db.add(row)
        db.flush()
        return row
    if clean_documents:
        existing = [part for part in (row.document_path or "").split(",") if part]
        merged = existing + [part for part in clean_documents if part not in existing]
        row.document_path = ",".join(merged)[:600]
    if note and note not in (row.note or ""):
        row.note = note
    return row


def ensure_restaurant_for_owner(db: Session, user: User, name: str, **fields: Any) -> Restaurant:
    """Create a draft restaurant once; idempotent for onboarding retry.

    Only a restaurant owned by this user may be updated. A staff member linked
    to someone else's restaurant must not be able to overwrite its details.
    """
    existing = db.query(Restaurant).filter(Restaurant.owner_user_id == user.id).first()
    if existing is None:
        existing = next(
            (
                link.restaurant
                for link in user.user_roles
                if link.restaurant is not None and link.restaurant.owner_user_id == user.id
            ),
            None,
        )
    if existing is not None:
        return existing
    slug = slugify(name)
    suffix = 1
    while db.query(Restaurant).filter(Restaurant.slug == slug).first() is not None:
        suffix += 1
        slug = f"{slugify(name)}-{suffix}"
    restaurant = Restaurant(
        owner_user_id=user.id,
        name=name,
        slug=slug,
        approval_status="PENDING",
        is_open=True,
        **{key: value for key, value in fields.items() if hasattr(Restaurant, key)},
    )
    db.add(restaurant)
    db.flush()
    db.add(UserRoleLink(user_id=user.id, role_id=restaurant_admin_role_id(db), restaurant_id=restaurant.id))
    db.flush()
    return restaurant


def restaurant_admin_role_id(db: Session) -> int:
    from app.models import Role

    role = db.query(Role).filter(Role.name == "RESTAURANT_ADMIN").first()
    if role is None:
        role = Role(name="RESTAURANT_ADMIN", description="Restaurant owner", is_system=True)
        db.add(role)
        db.flush()
    return role.id


# Imported late to avoid a circular import at module import time.
from app.models import SupportTicket, UserRole as UserRoleLink  # noqa: E402
