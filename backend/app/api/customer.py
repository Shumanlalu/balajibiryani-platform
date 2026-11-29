"""Customer-facing addresses, cart, orders, chat, notifications and support."""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, ok
from app.models import (
    Address,
    Cart,
    CartItem,
    ChatMessage,
    Coupon,
    IssueReport,
    Item,
    Notification,
    Order,
    OrderEvent,
    OrderItem,
    Payment,
    Review,
    Role,
    Restaurant,
    SupportTicket,
    TicketMessage,
    User,
    UserRole,
)
from app.schemas import (
    AddressIn,
    AddressPatchIn,
    CancelIn,
    CartItemIn,
    CartItemPatchIn,
    ChatIn,
    CouponValidateIn,
    IssueIn,
    NotificationReadIn,
    OrderCreateIn,
    QuoteIn,
    ReviewIn,
    SupportTicketIn,
    TicketMessageIn,
)
from app.security import (
    CurrentUser,
    check_rate_limit,
    has_permission,
    public_id,
    require_approved,
    restaurant_scope_ids,
)
from app.services import (
    audit,
    build_order_line,
    check_restaurant_accepting_orders,
    create_refund,
    get_config,
    initial_order_status,
    iso,
    jdumps,
    jloads,
    model_dict,
    notify,
    notify_order_participants,
    price_order,
    reserve_order_stock,
    serialize_order,
    ticket_number,
    tracking_http_response,
    transition_order,
    utcnow,
    validate_coupon,
)

router = APIRouter(tags=["customer"])


def _active(user: User) -> User:
    return require_approved(user)


# ---------------------------------------------------------------------------
# Addresses
# ---------------------------------------------------------------------------
@router.get("/addresses")
def list_addresses(user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    rows = db.query(Address).filter(Address.user_id == user.id).order_by(Address.id).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.post("/addresses")
def create_address(payload: AddressIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    if payload.is_default:
        db.query(Address).filter(Address.user_id == user.id).update({Address.is_default: False})
    row = Address(user_id=user.id, **payload.model_dump())
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)


@router.patch("/addresses/{address_id}")
def patch_address(address_id: int, payload: AddressPatchIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    row = db.get(Address, address_id)
    if row is None or row.user_id != user.id:
        raise AppError("NOT_FOUND", "That address isn't in your address book.", 404)
    data = payload.model_dump(exclude_none=True)
    if data.get("is_default"):
        db.query(Address).filter(Address.user_id == user.id).update({Address.is_default: False})
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    return ok(model_dict(row))


@router.delete("/addresses/{address_id}")
def delete_address(address_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    row = db.get(Address, address_id)
    if row is None or row.user_id != user.id:
        raise AppError("NOT_FOUND", "That address isn't in your address book.", 404)
    db.delete(row)
    db.commit()
    return ok(None, 204)


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------
def _get_cart(db: Session, user_id: int, restaurant_id: int | None = None) -> Cart | None:
    stmt = select(Cart).where(Cart.user_id == user_id)
    if restaurant_id is not None:
        stmt = stmt.where(Cart.restaurant_id == restaurant_id)
    return db.scalars(stmt.order_by(Cart.id).limit(1)).first()


def _cart_payload(db: Session, cart: Cart | None) -> dict[str, Any]:
    if cart is None:
        return {"restaurant_id": None, "items": [], "subtotal_cents": 0, "total_cents": 0}
    lines: list[dict] = []
    for entry in cart.items:
        if entry.item_id is None:
            continue
        try:
            line = build_order_line(
                db, entry.item_id, entry.quantity, jloads(entry.options_json, []), entry.note
            )
        except AppError as exc:
            line = {
                "cart_item_id": entry.id,
                "item_id": entry.item_id,
                "quantity": entry.quantity,
                "unavailable": True,
                "reason": exc.message or exc.code,
                "line_total_cents": 0,
            }
        line["cart_item_id"] = entry.id
        lines.append(line)
    subtotal = sum(line.get("line_total_cents", 0) for line in lines)
    return {
        "id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": lines,
        "subtotal_cents": subtotal,
        "total_cents": subtotal,
    }


@router.get("/cart")
def get_cart(user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    return ok(_cart_payload(db, _get_cart(db, user.id)))


@router.post("/cart/items")
def add_cart_item(payload: CartItemIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    menu_item = db.get(Item, payload.item_id)
    if menu_item is None:
        raise AppError("ITEM_UNAVAILABLE", "That dish is not on the menu.", 400)
    build_order_line(db, payload.item_id, payload.quantity, payload.options, payload.note)
    cart = _get_cart(db, user.id)
    if cart is not None and cart.restaurant_id != menu_item.restaurant_id:
        raise AppError(
            "CART_RESTAURANT_MISMATCH",
            "Your cart is from another kitchen. Finish that order first.",
            409,
        )
    if cart is None:
        cart = Cart(user_id=user.id, restaurant_id=menu_item.restaurant_id)
        db.add(cart)
        db.flush()
    options = jdumps(payload.options)
    existing = next(
        (
            row
            for row in cart.items
            if row.item_id == payload.item_id and row.options_json == options
        ),
        None,
    )
    if existing:
        existing.quantity += payload.quantity
        if payload.note:
            existing.note = payload.note
    else:
        existing = CartItem(
            cart_id=cart.id,
            item_id=payload.item_id,
            quantity=payload.quantity,
            options_json=options,
            note=payload.note,
        )
        db.add(existing)
    db.commit()
    return ok(_cart_payload(db, cart), 201)


@router.patch("/cart/items/{item_id}")
def patch_cart_item(
    item_id: int, payload: CartItemPatchIn, user: CurrentUser, db: Session = Depends(get_db)
):
    _active(user)
    cart = _get_cart(db, user.id)
    entry = db.get(CartItem, item_id)
    if cart is None or entry is None or entry.cart_id != cart.id:
        raise AppError("NOT_FOUND", "That cart item isn't yours.", 404)
    quantity = payload.quantity if payload.quantity is not None else entry.quantity
    options = payload.options if payload.options is not None else jloads(entry.options_json, [])
    build_order_line(db, entry.item_id or 0, quantity, options, payload.note or entry.note)
    entry.quantity = quantity
    entry.options_json = jdumps(options)
    if payload.note is not None:
        entry.note = payload.note
    db.commit()
    return ok(_cart_payload(db, cart))


@router.delete("/cart/items/{item_id}")
def delete_cart_item(item_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    cart = _get_cart(db, user.id)
    entry = db.get(CartItem, item_id)
    if cart is None or entry is None or entry.cart_id != cart.id:
        raise AppError("NOT_FOUND", "That cart item isn't yours.", 404)
    db.delete(entry)
    db.commit()
    return ok(_cart_payload(db, cart))


# ---------------------------------------------------------------------------
# Coupons / quotes / orders
# ---------------------------------------------------------------------------
@router.post("/coupons/validate")
def coupon_validate(payload: CouponValidateIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    coupon, discount, reason = validate_coupon(db, payload.code, payload.restaurant_id, payload.subtotal_cents)
    return ok(
        {
            "valid": reason is None,
            "discount_cents": discount,
            "reason": reason,
            "code": coupon.code if coupon else payload.code,
        }
    )


@router.post("/orders/quote")
def quote_order(payload: QuoteIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    lines = [
        build_order_line(db, item.item_id, item.quantity, item.options, item.note)
        for item in payload.items
    ]
    breakdown = price_order(db, payload.restaurant_id, lines, payload.coupon_code)
    breakdown["address_id"] = payload.address_id
    return ok(breakdown)


def _order_access(db: Session, order_id: int, user: User) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise AppError("NOT_FOUND", "We couldn't find that order. It may have wandered off.", 404)
    if order.status == "PENDING_APPROVAL":
        # Only the customer and authorized admins may see an order before approval.
        if order.user_id == user.id or has_permission(user, "orders.view", "*"):
            return order
        raise AppError("NOT_FOUND", "We couldn't find that order. It may have wandered off.", 404)
    if order.user_id == user.id:
        return order
    if order.delivery is not None and order.delivery.partner_id == user.id:
        return order
    if order.restaurant_id is not None and order.restaurant_id in restaurant_scope_ids(user):
        return order
    if has_permission(user, "orders.view", "*"):
        return order
    raise AppError("FORBIDDEN", "This order belongs to someone else's thali.", 403)


@router.post("/orders")
def create_order(
    payload: OrderCreateIn,
    request: Request,
    user: CurrentUser,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    _active(user)
    if not idempotency_key:
        raise AppError("MISSING_IDEMPOTENCY_KEY", "Please include an Idempotency-Key header.", 400)
    existing = db.query(Order).filter(
        Order.idempotency_key == idempotency_key, Order.user_id == user.id
    ).first()
    if existing is not None:
        return ok(serialize_order(existing, db), 200)
    cart = _get_cart(db, user.id)
    if cart is None or not cart.items:
        raise AppError("CART_EMPTY", "Your cart is empty. Let's add something tasty first.", 400)
    address = db.get(Address, payload.address_id)
    if address is None or address.user_id != user.id:
        raise AppError("ADDRESS_INVALID", "Please choose one of your saved addresses.", 400)
    methods = get_config(db, "payment.methods", ["COD", "MANUAL"])
    if payload.payment_method not in ("COD", "MANUAL", "MOCK") or (
        isinstance(methods, list) and payload.payment_method not in methods and payload.payment_method != "MOCK"
    ):
        raise AppError("PAYMENT_METHOD_INVALID", "That payment method isn't on the menu.", 400)
    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise AppError("NOT_FOUND", "That restaurant is no longer available.", 404)
    check_restaurant_accepting_orders(db, restaurant)
    lines = [
        build_order_line(db, entry.item_id or 0, entry.quantity, jloads(entry.options_json, []), entry.note)
        for entry in cart.items
    ]
    breakdown = price_order(db, restaurant.id, lines, payload.coupon_code)
    reserve_order_stock(db, lines)
    address_snapshot = model_dict(address)
    policy_snapshot = {
        "fees": {
            "delivery_cents": breakdown["delivery_fee_cents"],
            "service_cents": breakdown["service_fee_cents"],
            "tax_percent": get_config(db, "fees.tax_percent", 5),
        },
        "cancellation": {
            "before_prepare_percent": get_config(db, "cancellation.refund_before_prepare_percent", 100),
            "after_prepare_percent": get_config(db, "cancellation.refund_after_prepare_percent", 50),
        },
        "payment_method": payload.payment_method,
    }
    status = initial_order_status(db, breakdown["total_cents"])
    order = Order(
        public_id=public_id("BH"),
        user_id=user.id,
        restaurant_id=restaurant.id,
        address_id=address.id,
        address_snapshot_json=jdumps(address_snapshot),
        status=status,
        payment_status="PENDING",
        payment_method=payload.payment_method,
        subtotal_cents=breakdown["subtotal_cents"],
        discount_cents=breakdown["discount_cents"],
        delivery_fee_cents=breakdown["delivery_fee_cents"],
        service_fee_cents=breakdown["service_fee_cents"],
        tax_cents=breakdown["tax_cents"],
        total_cents=breakdown["total_cents"],
        coupon_code=breakdown["coupon_code"],
        policy_snapshot_json=jdumps(policy_snapshot),
        idempotency_key=idempotency_key,
        scheduled_for=payload.scheduled_for.replace(tzinfo=None) if payload.scheduled_for else None,
        note=payload.note,
    )
    db.add(order)
    db.flush()
    for line in lines:
        db.add(
            OrderItem(
                order_id=order.id,
                item_id=line["item_id"],
                name_snapshot=line["name_snapshot"],
                image_url=line["image_url"],
                unit_price_cents=line["unit_price_cents"],
                options_json=jdumps(line["options_json"]),
                quantity=line["quantity"],
                line_total_cents=line["line_total_cents"],
                note=line.get("note"),
            )
        )
    db.add(
        Payment(
            order_id=order.id,
            provider="COD" if payload.payment_method == "COD" else "MOCK",
            reference=None,
            status="PENDING",
            amount_cents=order.total_cents,
            raw_json=jdumps({"method": payload.payment_method}),
        )
    )
    db.add(
        OrderEvent(
            order_id=order.id,
            from_status=None,
            to_status=status,
            actor_id=user.id,
            actor_role="CUSTOMER",
            note="Order placed",
        )
    )
    if breakdown["coupon_id"]:
        coupon = db.get(Coupon, breakdown["coupon_id"])
        if coupon:
            coupon.used_count += 1
    for entry in list(cart.items):
        db.delete(entry)
    db.delete(cart)
    db.flush()
    notify_order_participants(
        db,
        order,
        "New order",
        f"Order {order.public_id} has landed in the kitchen.",
        "order",
        {"order_id": order.id, "status": status},
    )
    db.commit()
    # Auto-assign the nearest configured partner only when explicitly enabled.
    if status == "APPROVED" and get_config(db, "delivery.auto_assign", False):
        from app.services import assign_partner

        partner = (
            db.query(User)
            .join(UserRole, UserRole.user_id == User.id)
            .join(Role, UserRole.role_id == Role.id)
            .filter(Role.name == "DELIVERY_PARTNER", User.delivery_online.is_(True), User.is_approved.is_(True))
            .first()
        )
        if partner:
            assign_partner(db, order, partner, None)
    return ok(serialize_order(order, db), 201)


@router.get("/orders/mine")
def my_orders(
    user: CurrentUser,
    status: str | None = None,
    page: int = 1,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    _active(user)
    stmt = select(Order).where(Order.user_id == user.id)
    if status:
        stmt = stmt.where(Order.status == status.upper())
    total = len(db.scalars(stmt).all())
    rows = db.scalars(
        stmt.order_by(Order.created_at.desc()).offset((max(1, page) - 1) * limit).limit(min(100, limit))
    ).all()
    return ok(
        {
            "items": [serialize_order(row, db, include_items=False) for row in rows],
            "total": total,
            "page": max(1, page),
        }
    )


@router.get("/orders/{order_id}")
def order_detail(order_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    return ok(serialize_order(_order_access(db, order_id, user), db))


def _mask_phone(value: str | None) -> str:
    if not value:
        return ""
    digits = re.sub(r"\D", "", value)
    return "••••" + (digits[-4:] if len(digits) >= 4 else digits)


def _contact(label: str, name: str, phone: str | None) -> dict[str, str] | None:
    if not phone:
        return None
    return {
        "label": label,
        "name": name,
        "phone": phone,
        "masked": _mask_phone(phone),
        "tel": "tel:" + re.sub(r"[\s-]", "", phone),
    }


@router.get("/orders/{order_id}/contact")
def order_contact(
    order_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    """Order-scoped contact disclosure. Never returned by polling/tracking endpoints."""
    _active(user)
    check_rate_limit(f"order:contact:{user.id}", 30, 60)
    order = _order_access(db, order_id, user)

    is_customer = order.user_id == user.id
    is_partner = order.delivery is not None and order.delivery.partner_id == user.id
    is_restaurant = (
        order.restaurant_id is not None and order.restaurant_id in restaurant_scope_ids(user)
    )
    is_admin = has_permission(user, "orders.view", "*") and not (
        is_customer or is_partner or is_restaurant
    )
    if not (is_customer or is_partner or is_restaurant or is_admin):
        raise AppError("FORBIDDEN", "This order belongs to someone else's thali.", 403)

    snapshot = jloads(order.address_snapshot_json, {})
    if not isinstance(snapshot, dict):
        snapshot = {}
    customer_name = (
        snapshot.get("full_name")
        or (order.user.full_name if order.user else None)
        or (order.user.username if order.user else "Customer")
    )
    customer_phone = snapshot.get("contact") or (order.user.phone if order.user else None)

    partner = db.get(User, order.delivery.partner_id) if order.delivery is not None else None
    partner_contact = _contact(
        "Delivery partner",
        (partner.full_name or partner.username) if partner else "Delivery partner",
        partner.phone if partner else None,
    )
    restaurant_contact = _contact(
        "Restaurant",
        order.restaurant.name if order.restaurant else "Restaurant",
        order.restaurant.phone if order.restaurant else None,
    )
    customer_contact = _contact("Customer", customer_name, customer_phone)

    contacts: list[dict[str, str]] = []
    if is_customer or is_admin or is_restaurant:
        if partner_contact:
            contacts.append(partner_contact)
    if is_customer or is_admin:
        if restaurant_contact:
            contacts.append(restaurant_contact)
    if is_partner or is_restaurant or is_admin:
        if customer_contact:
            contacts.append(customer_contact)

    role = (
        "customer" if is_customer else "partner" if is_partner
        else "restaurant" if is_restaurant else "admin"
    )
    audit(db, request, user, "CONTACT_VIEW", "order", order.id, {"viewer_role": role})
    db.commit()
    return ok(
        {
            "order_id": order.id,
            "public_id": order.public_id,
            "viewer_role": role,
            "contacts": contacts,
        }
    )


@router.get("/orders/{order_id}/tracking")
def order_tracking(
    order_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    """Customer's own order only; ETag-backed polling with no private history."""
    _active(user)
    order = _order_access(db, order_id, user)
    # The customer tracking view is deliberately narrower than generic order
    # detail: restaurant/partner/admin access lives on their own scoped routes.
    if order.user_id != user.id:
        raise AppError("NOT_FOUND", "That tracking view isn't available.", 404)
    return tracking_http_response(db, order, request)


@router.get("/orders/{order_id}/events")
def order_events(order_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    order = _order_access(db, order_id, user)
    rows = sorted(order.events, key=lambda event: event.id)
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: int, payload: CancelIn, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    _active(user)
    order = _order_access(db, order_id, user)
    if order.user_id != user.id and not has_permission(user, "orders.cancel", "*"):
        raise AppError("FORBIDDEN", "Only the customer or an admin can cancel this order.", 403)
    if order.status in ("CANCELLED", "DELIVERED", "REJECTED"):
        raise AppError("ORDER_INVALID_STATE", None, 409)
    policy = jloads(order.policy_snapshot_json, {})
    cancellation = policy.get("cancellation", {}) if isinstance(policy, dict) else {}
    percent = int(
        cancellation.get("after_prepare_percent", 50)
        if order.status in ("PREPARING", "READY_FOR_PICKUP", "ASSIGNED")
        else cancellation.get("before_prepare_percent", 100)
    )
    transition_order(db, order, "CANCELLED", user, payload.reason or "Cancelled by customer")
    if order.payment_method != "COD" and order.total_cents:
        create_refund(
            db,
            order,
            round(order.total_cents * percent / 100),
            payload.reason or "Order cancelled",
            user,
        )
    if order.delivery is not None and order.delivery.status in ("OFFERED", "ASSIGNED"):
        order.delivery.status = "CANCELLED"
    audit(db, request, user, "cancel", "orders", order.id, {"reason": payload.reason})
    db.commit()
    return ok(serialize_order(order, db))


@router.post("/orders/{order_id}/review")
def review_order(order_id: int, payload: ReviewIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    order = _order_access(db, order_id, user)
    if order.user_id != user.id:
        raise AppError("FORBIDDEN", "Only the customer who ate it can review it.", 403)
    if order.status != "DELIVERED":
        raise AppError("ORDER_INVALID_STATE", "You can only review after delivery. Patience, young padawan.", 409)
    if db.query(Review).filter(Review.order_id == order.id).first():
        raise AppError("REVIEW_EXISTS", "You already reviewed this order.", 409)
    review = Review(
        order_id=order.id,
        user_id=user.id,
        restaurant_id=order.restaurant_id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(review)
    db.flush()
    if order.restaurant_id:
        restaurant = db.get(Restaurant, order.restaurant_id)
        if restaurant:
            avg, count = db.query(func.avg(Review.rating), func.count(Review.id)).filter(
                Review.restaurant_id == restaurant.id
            ).one()
            restaurant.avg_rating = round(float(avg or 0), 2)
            del count
    db.commit()
    return ok(model_dict(review), 201)


@router.post("/orders/{order_id}/report")
def report_issue(order_id: int, payload: IssueIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    order = _order_access(db, order_id, user)
    report = IssueReport(
        order_id=order.id,
        user_id=user.id,
        issue_type=payload.issue_type,
        item_name=payload.item_name,
        description=payload.description,
        status="OPEN",
    )
    db.add(report)
    db.commit()
    if order.restaurant_id:
        restaurant = db.get(Restaurant, order.restaurant_id)
        if restaurant:
            notify(db, restaurant.owner_user_id, "Issue reported", f"Order {order.public_id}: {payload.issue_type}", "issue")
    return ok(model_dict(report), 201)


# ---------------------------------------------------------------------------
# Chat (only during active delivery)
# ---------------------------------------------------------------------------
def _chat_order(db: Session, order_id: int, user: User) -> Order:
    order = _order_access(db, order_id, user)
    delivery = order.delivery
    if delivery is None or delivery.status not in ("ASSIGNED", "PICKED_UP"):
        raise AppError(
            "CHAT_CLOSED",
            "Chat opens only while your order is out for delivery. No chatting with the chef's ghost.",
            409,
        )
    if order.user_id != user.id and (delivery.partner_id != user.id):
        # Admins use /admin/messages with an explicit reason instead.
        raise AppError("FORBIDDEN", "This conversation is private to the order participants.", 403)
    return order


@router.get("/orders/{order_id}/chat")
def get_chat(order_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    order = _chat_order(db, order_id, user)
    rows = db.query(ChatMessage).filter(ChatMessage.order_id == order.id).order_by(ChatMessage.id).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.get("/orders/{order_id}/chat/since")
def get_chat_since(
    order_id: int, user: CurrentUser, after: int = 0, db: Session = Depends(get_db)
):
    _active(user)
    order = _chat_order(db, order_id, user)
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.order_id == order.id, ChatMessage.id > after)
        .order_by(ChatMessage.id)
        .all()
    )
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.post("/orders/{order_id}/chat")
def post_chat(order_id: int, payload: ChatIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    order = _chat_order(db, order_id, user)
    row = ChatMessage(order_id=order.id, sender_id=user.id, body=payload.body)
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
@router.get("/notifications")
def list_notifications(
    user: CurrentUser,
    unread_only: bool = False,
    page: int = 1,
    limit: int = 20,
    db: Session = Depends(get_db),
):
    _active(user)
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    total = len(db.scalars(stmt).all())
    rows = db.scalars(
        stmt.order_by(Notification.created_at.desc()).offset((max(1, page) - 1) * limit).limit(min(100, limit))
    ).all()
    return ok(
        {"items": [model_dict(row) for row in rows], "total": total, "page": max(1, page)}
    )


@router.post("/notifications/read")
def mark_notifications_read(
    payload: NotificationReadIn, user: CurrentUser, db: Session = Depends(get_db)
):
    _active(user)
    query = db.query(Notification).filter(Notification.user_id == user.id, Notification.is_read.is_(False))
    if payload.ids:
        query = query.filter(Notification.id.in_(payload.ids))
    count = query.update({Notification.is_read: True}, synchronize_session=False)
    db.commit()
    return ok({"updated": count})


# ---------------------------------------------------------------------------
# Support tickets
# ---------------------------------------------------------------------------
def _ticket(db: Session, ticket_id: int, user: User) -> SupportTicket:
    ticket = db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise AppError("NOT_FOUND", "That ticket is not in our file cabinet.", 404)
    if ticket.user_id != user.id and not has_permission(user, "support.manage", "*"):
        raise AppError("FORBIDDEN", "This ticket belongs to someone else.", 403)
    return ticket


@router.get("/support/tickets")
def list_tickets(user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    stmt = select(SupportTicket)
    if not has_permission(user, "support.manage", "*"):
        stmt = stmt.where(SupportTicket.user_id == user.id)
    rows = db.scalars(stmt.order_by(SupportTicket.created_at.desc())).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.post("/support/tickets")
def create_ticket(payload: SupportTicketIn, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    if payload.order_id is not None:
        _order_access(db, payload.order_id, user)
    row = SupportTicket(
        ticket_no=ticket_number(db),
        user_id=user.id,
        order_id=payload.order_id,
        category=payload.category,
        subject=payload.subject,
        description=payload.description,
        status="OPEN",
        priority="NORMAL",
    )
    db.add(row)
    db.commit()
    data = model_dict(row)
    data["messages"] = []
    return ok(data, 201)


@router.get("/support/tickets/{ticket_id}")
def ticket_detail(ticket_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    _active(user)
    ticket = _ticket(db, ticket_id, user)
    data = model_dict(ticket)
    data["messages"] = [model_dict(msg) for msg in ticket.messages]
    return ok(data)


@router.post("/support/tickets/{ticket_id}/messages")
def ticket_message(
    ticket_id: int, payload: TicketMessageIn, user: CurrentUser, db: Session = Depends(get_db)
):
    _active(user)
    ticket = _ticket(db, ticket_id, user)
    row = TicketMessage(
        ticket_id=ticket.id,
        sender_id=user.id,
        message=payload.message,
        is_staff=has_permission(user, "support.manage", "*"),
    )
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)
