"""Delivery partner onboarding, offers, OTP proof, history and earnings."""
from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, ok
from app.models import (
    Delivery,
    DeliveryAssignment,
    IssueReport,
    Order,
    Payout,
    User,
    Verification,
)
from app.schemas import (
    DeliveredIn,
    DeliveryIssueIn,
    DeliveryPatchIn,
    DeliveryRegisterIn,
    FailIn,
    LocationUpdateIn,
    OnlineIn,
    PickupIn,
    ReasonIn,
)
from app.security import CurrentUser, check_rate_limit, require_approved, role_names
from app.services import (
    audit as write_audit,
    create_payout,
    ensure_verification_for_owner,
    jdumps,
    jloads,
    model_dict,
    notify,
    record_partner_location,
    serialize_order,
    snapshot_trip_coordinates,
    tracking_http_response,
    transition_order,
    utcnow,
)

router = APIRouter(tags=["delivery"])


def partner(user: User) -> User:
    require_approved(user)
    if "DELIVERY_PARTNER" not in role_names(user):
        raise AppError("FORBIDDEN", "This route is for delivery partners only.", 403)
    return user


def _delivery_for_partner(db: Session, delivery_id: int, user: User) -> Delivery:
    delivery = db.get(Delivery, delivery_id)
    if delivery is None or delivery.partner_id != user.id:
        raise AppError("NOT_FOUND", "That delivery isn't assigned to you.", 404)
    return delivery


def _assignment_for_delivery(db: Session, delivery: Delivery, user: User) -> DeliveryAssignment | None:
    return (
        db.query(DeliveryAssignment)
        .filter(
            DeliveryAssignment.partner_id == user.id,
            DeliveryAssignment.order_id == delivery.order_id,
        )
        .order_by(DeliveryAssignment.id.desc())
        .first()
    )


@router.post("/delivery/register")
async def register_delivery(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    try:
        raw = await request.json()
    except Exception:
        raw = {}
    payload = DeliveryRegisterIn.model_validate(raw or {})
    if payload.full_name:
        user.full_name = payload.full_name
    if payload.phone:
        user.phone = payload.phone
    documents = list(payload.documents or [])
    if payload.document_path and payload.document_path not in documents:
        documents.append(payload.document_path)
    note = payload.vehicle_type or ""
    if payload.vehicle_number:
        note = f"{note} · {payload.vehicle_number}".strip(" ·")
    if payload.city:
        note = f"{note} · {payload.city}".strip(" ·")
    ensure_verification_for_owner(
        db,
        user,
        "DELIVERY",
        payload.document_type or "IDENTITY_PROOF",
        documents=documents,
        note=note or None,
    )
    db.commit()
    write_audit(db, request, user, "register", "delivery", user.id, {"documents": len(payload.documents or [])})
    return ok({"user": {"id": user.id, "full_name": user.full_name, "phone": user.phone}, "pending_verification": True}, 201)


@router.get("/delivery/mine/status")
def delivery_status(user: CurrentUser, db: Session = Depends(get_db)):
    """Pending partners can see their real verification state."""
    if "DELIVERY_PARTNER" not in role_names(user):
        raise AppError("FORBIDDEN", "This route is for delivery partners only.", 403)
    rows = (
        db.query(Verification)
        .filter(Verification.user_id == user.id, Verification.entity_type == "DELIVERY")
        .order_by(Verification.created_at.desc())
        .all()
    )
    return ok(
        {
            "id": user.id,
            "full_name": user.full_name,
            "phone": user.phone,
            "is_online": user.delivery_online,
            "is_approved": user.is_approved,
            "approval_status": "APPROVED" if user.is_approved else "PENDING",
            "verifications": [model_dict(row) for row in rows],
        }
    )


@router.get("/delivery/me")
def delivery_me(user: CurrentUser, db: Session = Depends(get_db)):
    partner(user)
    verifications = (
        db.query(Verification)
        .filter(Verification.user_id == user.id, Verification.entity_type == "DELIVERY")
        .order_by(Verification.created_at.desc())
        .all()
    )
    return ok(
        {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "phone": user.phone,
            "is_online": user.delivery_online,
            "is_approved": user.is_approved,
            "approval_status": "APPROVED" if user.is_approved else "PENDING",
            "verifications": [model_dict(row) for row in verifications],
        }
    )


@router.patch("/delivery/me")
def patch_delivery_me(payload: DeliveryPatchIn, user: CurrentUser, db: Session = Depends(get_db)):
    partner(user)
    data = payload.model_dump(exclude_none=True)
    for key, value in data.items():
        if hasattr(user, key):
            setattr(user, key, value)
    db.commit()
    return ok(
        {
            "id": user.id,
            "username": user.username,
            "full_name": user.full_name,
            "phone": user.phone,
            "is_online": user.delivery_online,
        }
    )


@router.post("/delivery/availability")
def availability(payload: OnlineIn, user: CurrentUser, db: Session = Depends(get_db)):
    partner(user)
    user.delivery_online = payload.online
    db.commit()
    return ok({"online": user.delivery_online})


@router.get("/delivery/assignments")
def list_assignments(
    user: CurrentUser, status: str | None = None, db: Session = Depends(get_db)
):
    partner(user)
    stmt = select(DeliveryAssignment).where(DeliveryAssignment.partner_id == user.id)
    if status:
        stmt = stmt.where(DeliveryAssignment.status == status.upper())
    rows = db.scalars(stmt.order_by(DeliveryAssignment.created_at.desc())).all()
    items = []
    for row in rows:
        data = model_dict(row)
        order = db.get(Order, row.order_id)
        data["order"] = serialize_order(order, db, include_items=False) if order else None
        items.append(data)
    return ok({"items": items, "total": len(items), "page": 1})


@router.post("/delivery/assignments/{assignment_id}/location")
def share_location(
    assignment_id: int,
    payload: LocationUpdateIn,
    user: CurrentUser,
    db: Session = Depends(get_db),
):
    """Foreground-only position ping for the partner's own active assignment."""
    partner(user)
    check_rate_limit(f"delivery:location:{user.id}", limit=30, window_seconds=60)
    assignment = db.get(DeliveryAssignment, assignment_id)
    if assignment is None or assignment.partner_id != user.id:
        raise AppError("NOT_FOUND", "That assignment isn't yours.", 404)
    row = record_partner_location(db, user, assignment, payload)
    return ok({
        "order_id": row.order_id,
        "recorded_at": row.recorded_at.isoformat() if row.recorded_at else None,
        "sequence": row.sequence,
        "accepted": True,
    })


@router.get("/delivery/assignments/{assignment_id}/tracking")
def assignment_tracking(
    assignment_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    partner(user)
    assignment = db.get(DeliveryAssignment, assignment_id)
    if assignment is None or assignment.partner_id != user.id:
        raise AppError("NOT_FOUND", "That assignment isn't yours.", 404)
    order = db.get(Order, assignment.order_id)
    if order is None:
        raise AppError("NOT_FOUND", "That order is no longer available.", 404)
    return tracking_http_response(db, order, request)


@router.post("/delivery/assignments/{assignment_id}/accept")
def accept_assignment(
    assignment_id: int, user: CurrentUser, db: Session = Depends(get_db)
):
    partner(user)
    assignment = db.get(DeliveryAssignment, assignment_id)
    if assignment is None or assignment.partner_id != user.id:
        raise AppError("NOT_FOUND", "That offer isn't yours.", 404)
    if assignment.status != "OFFERED":
        raise AppError("ASSIGNMENT_INVALID_STATE", "That offer is already closed.", 409)
    active = (
        db.query(Delivery)
        .filter(
            Delivery.partner_id == user.id,
            Delivery.status.in_(["ASSIGNED", "PICKED_UP"]),
            Delivery.order_id != assignment.order_id,
        )
        .first()
    )
    if active:
        raise AppError("PARTNER_BUSY", "Finish your current delivery before taking another.", 409)
    order = db.get(Order, assignment.order_id)
    if order is None:
        raise AppError("NOT_FOUND", "That order disappeared.", 404)
    assignment.status = "ACCEPTED"
    delivery = order.delivery
    if delivery is None:
        delivery = Delivery(order_id=order.id, proof_json="{}")
        db.add(delivery)
        db.flush()
    delivery.partner_id = user.id
    delivery.status = "ASSIGNED"
    delivery.accepted_at = utcnow()
    snapshot_trip_coordinates(db, order)
    db.flush()
    if order.status in ("READY_FOR_PICKUP", "FAILED_DELIVERY"):
        transition_order(db, order, "ASSIGNED", user, "Partner accepted delivery")
    else:
        db.commit()
    notify(db, order.user_id, "Delivery partner assigned", f"Your order {order.public_id} is on its way.", "delivery")
    return ok({"assignment": model_dict(assignment), "delivery": model_dict(delivery)})


@router.post("/delivery/assignments/{assignment_id}/reject")
def reject_assignment(
    assignment_id: int, payload: ReasonIn, user: CurrentUser, db: Session = Depends(get_db)
):
    partner(user)
    assignment = db.get(DeliveryAssignment, assignment_id)
    if assignment is None or assignment.partner_id != user.id:
        raise AppError("NOT_FOUND", "That offer isn't yours.", 404)
    if assignment.status != "OFFERED":
        raise AppError("ASSIGNMENT_INVALID_STATE", "That offer is already closed.", 409)
    assignment.status = "REJECTED"
    order = db.get(Order, assignment.order_id)
    if order and order.delivery:
        order.delivery.partner_id = None
        order.delivery.status = "OFFERED"
        order.delivery.note = payload.reason
    db.commit()
    return ok(model_dict(assignment))


@router.post("/deliveries/{delivery_id}/pickup")
def pickup(delivery_id: int, payload: PickupIn, user: CurrentUser, db: Session = Depends(get_db)):
    partner(user)
    delivery = _delivery_for_partner(db, delivery_id, user)
    if delivery.status != "ASSIGNED":
        raise AppError("DELIVERY_INVALID_STATE", "This parcel isn't ready for pickup.", 409)
    if payload.pickup_otp is not None and payload.pickup_otp != delivery.pickup_otp:
        raise AppError("INVALID_PICKUP_OTP", "That pickup OTP doesn't match. Ask the restaurant again.", 400)
    delivery.status = "PICKED_UP"
    delivery.picked_at = utcnow()
    delivery.delivery_otp = f"{secrets.randbelow(1000000):06d}"
    assignment = _assignment_for_delivery(db, delivery, user)
    if assignment is not None:
        assignment.status = "PICKED_UP"
    order = db.get(Order, delivery.order_id)
    if order:
        transition_order(db, order, "PICKED_UP", user, "Picked up by partner")
        notify(
            db,
            order.user_id,
            "Delivery OTP",
            f"Share OTP {delivery.delivery_otp} when the partner arrives.",
            "delivery",
            {"order_id": order.id, "delivery_otp": delivery.delivery_otp},
        )
    db.commit()
    return ok(model_dict(delivery, {"pickup_otp"}))


@router.post("/deliveries/{delivery_id}/delivered")
def delivered(
    delivery_id: int, payload: DeliveredIn, user: CurrentUser, db: Session = Depends(get_db)
):
    partner(user)
    delivery = _delivery_for_partner(db, delivery_id, user)
    if delivery.status != "PICKED_UP":
        raise AppError("DELIVERY_INVALID_STATE", "You need to pick up the order first.", 409)
    if payload.delivery_otp != delivery.delivery_otp:
        raise AppError("INVALID_DELIVERY_OTP", "Wrong delivery OTP. Double-check with the customer.", 400)
    delivery.status = "DELIVERED"
    delivery.delivered_at = utcnow()
    assignment = _assignment_for_delivery(db, delivery, user)
    if assignment is not None:
        assignment.status = "DELIVERED"
    delivery.proof_json = jdumps({"note": payload.proof_note, "otp_verified": True, "at": delivery.delivered_at.isoformat()})
    order = db.get(Order, delivery.order_id)
    if order:
        transition_order(db, order, "DELIVERED", user, "Delivered with OTP proof")
        create_payout(db, user.id, order.delivery_fee_cents, order.id)
        notify(db, order.user_id, "Delivered!", f"Order {order.public_id} has arrived. Enjoy!", "delivery")
    db.commit()
    return ok(model_dict(delivery, {"pickup_otp", "delivery_otp"}))


@router.post("/deliveries/{delivery_id}/fail")
def fail_delivery(
    delivery_id: int, payload: FailIn, user: CurrentUser, db: Session = Depends(get_db)
):
    partner(user)
    delivery = _delivery_for_partner(db, delivery_id, user)
    if delivery.status not in ("ASSIGNED", "PICKED_UP"):
        raise AppError("DELIVERY_INVALID_STATE", "This delivery cannot be failed right now.", 409)
    delivery.status = "FAILED"
    delivery.failed_attempts += 1
    delivery.note = payload.reason
    assignment = _assignment_for_delivery(db, delivery, user)
    if assignment is not None:
        assignment.status = "FAILED"
    order = db.get(Order, delivery.order_id)
    if order:
        transition_order(db, order, "FAILED_DELIVERY", user, payload.reason)
    else:
        db.commit()
    return ok(model_dict(delivery, {"pickup_otp", "delivery_otp"}))


@router.get("/delivery/history")
def history(user: CurrentUser, db: Session = Depends(get_db)):
    partner(user)
    rows = (
        db.query(Delivery)
        .filter(Delivery.partner_id == user.id, Delivery.status == "DELIVERED")
        .order_by(Delivery.delivered_at.desc())
        .all()
    )
    items = []
    for row in rows:
        data = model_dict(row, {"pickup_otp", "delivery_otp"})
        order = db.get(Order, row.order_id)
        data["order"] = serialize_order(order, db, include_items=False) if order else None
        items.append(data)
    return ok({"items": items, "total": len(items), "page": 1})


@router.get("/delivery/earnings")
def earnings(user: CurrentUser, db: Session = Depends(get_db)):
    partner(user)
    rows = (
        db.query(Payout)
        .filter(Payout.entity_type == "DELIVERY", Payout.entity_id == user.id)
        .order_by(Payout.created_at.desc())
        .all()
    )
    return ok(
        {
            "total_cents": sum(row.amount_cents for row in rows),
            "items": [model_dict(row) for row in rows],
            "total": len(rows),
            "page": 1,
        }
    )


@router.post("/delivery/issues")
def delivery_issue(
    payload: DeliveryIssueIn, user: CurrentUser, db: Session = Depends(get_db)
):
    partner(user)
    order = db.get(Order, payload.order_id)
    if order is None or (order.delivery is None or order.delivery.partner_id != user.id):
        raise AppError("NOT_FOUND", "That delivery isn't in your hands.", 404)
    row = IssueReport(
        order_id=order.id,
        user_id=user.id,
        issue_type="OTHER",
        description=payload.description,
        status="OPEN",
    )
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)
