"""Restaurant onboarding, settings, menu management and scoped order actions."""
from __future__ import annotations

import json
from typing import TypeVar

from fastapi import APIRouter, Depends, File, Request
from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from pydantic import BaseModel, ValidationError

from app.db import get_db
from app.errors import AppError, ok
from app.models import (
    Category,
    CustomizationGroup,
    CustomizationOption,
    Item,
    Order,
    Payout,
    Restaurant,
    RestaurantHoliday,
    RestaurantHours,
    Role,
    Staff,
    User,
    UserRole,
    Verification,
)
from app.schemas import (
    AvailabilityIn,
    CategoryActiveIn,
    CategoryIn,
    CategoryPatchIn,
    CustomizationsIn,
    HolidayIn,
    HolidaysIn,
    HourIn,
    HoursIn,
    ItemIn,
    ItemPatchIn,
    RestaurantPatchIn,
    RestaurantRegisterIn,
    StaffIn,
    ToggleIn,
    VerificationIn,
)
from app.security import (
    CurrentUser,
    has_permission,
    require_approved,
    require_restaurant_scope,
    restaurant_scope_ids,
)
from app.services import (
    audit as write_audit,
    ensure_restaurant_for_owner,
    ensure_verification_for_owner,
    get_config,
    jloads,
    model_dict,
    serialize_order,
    serialize_restaurant,
    tracking_http_response,
    transition_order,
    utcnow,
)
from app.uploads import DOC_EXTS, IMAGE_EXTS, form_text, public_path, save_upload

router = APIRouter(tags=["restaurant"])

T = TypeVar("T", bound=BaseModel)


def _apply_pickup_point(restaurant: Restaurant, latitude, longitude, accuracy_m=None) -> bool:
    """Set the kitchen's confirmed pickup pin, never an invented address."""
    if latitude is None and longitude is None and accuracy_m is None:
        return False
    if latitude is None or longitude is None:
        raise AppError(
            "VALIDATION_ERROR",
            "Send both latitude and longitude for the pickup point.",
            400,
        )
    restaurant.latitude = latitude
    restaurant.longitude = longitude
    restaurant.geo_accuracy_m = accuracy_m
    restaurant.geo_updated_at = utcnow()
    return True


async def read_payload(request: Request, model: type[T], documents: bool = False) -> T:
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" in content_type:
        form = await request.form()
        data = await form_text(form)
        uploaded = [
            save_upload(value, "documents", DOC_EXTS, "image/")
            if (value.content_type or "").startswith("image/")
            else save_upload(value, "documents", DOC_EXTS, "application/pdf")
            for key, value in form.multi_items()
            if key == "documents" and isinstance(value, UploadFile)
        ]
        if uploaded:
            data["documents"] = [public_path(path) for path in uploaded]
        return _validate(model, data)
    try:
        raw = await request.json()
    except Exception:
        raise AppError("VALIDATION_ERROR", "Please send a valid JSON body.", 422)
    return _validate(model, raw or {})


def _validate(model: type[T], data: dict) -> T:
    try:
        return model.model_validate(data)
    except ValidationError:
        raise AppError(
            "VALIDATION_ERROR",
            "Some fields are invalid. Please check them and try again.",
            422,
        )


def my_restaurant(user: User, db: Session) -> Restaurant:
    require_approved(user)
    ids = restaurant_scope_ids(user)
    if ids:
        restaurant_id = min(ids)
    else:
        owned = db.query(Restaurant).filter(Restaurant.owner_user_id == user.id).first()
        if owned is None:
            raise AppError("RESTAURANT_NOT_FOUND", "You don't have a restaurant yet. Let's open one!", 404)
        restaurant_id = owned.id
    require_restaurant_scope(restaurant_id, user, db, "restaurants.manage")
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise AppError("RESTAURANT_NOT_FOUND", "That restaurant has closed down.", 404)
    return restaurant


def _owned_restaurant(user: User, db: Session) -> Restaurant | None:
    """Find the user's restaurant without requiring approval (for status screens)."""
    ids = restaurant_scope_ids(user)
    if ids:
        candidate = db.get(Restaurant, min(ids))
        if candidate is not None:
            return candidate
    return db.query(Restaurant).filter(Restaurant.owner_user_id == user.id).first()


@router.get("/restaurant/mine/status")
def restaurant_status(user: CurrentUser, db: Session = Depends(get_db)):
    """Pending owners can see real approval state without accessing management APIs."""
    restaurant = _owned_restaurant(user, db)
    if restaurant is None:
        return ok(
            {
                "restaurant": None,
                "approval_status": "NOT_SUBMITTED",
                "account_approved": user.is_approved,
                "verifications": [],
            }
        )
    rows = (
        db.query(Verification)
        .filter(Verification.entity_type == "RESTAURANT", Verification.user_id == user.id)
        .order_by(Verification.created_at.desc())
        .all()
    )
    return ok(
        {
            "restaurant": serialize_restaurant(restaurant, detailed=True),
            "approval_status": restaurant.approval_status,
            "account_approved": user.is_approved,
            "verifications": [model_dict(row) for row in rows],
        }
    )


@router.post("/restaurant/register")
async def register_restaurant(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    payload = await read_payload(request, RestaurantRegisterIn, documents=True)
    restaurant = ensure_restaurant_for_owner(
        db,
        user,
        payload.restaurant_name,
        description=payload.description,
        phone=payload.phone,
        email=payload.email,
        address_line=payload.address_line,
        city=payload.city,
        pincode=payload.pincode,
        prep_time_min=payload.prep_time_min,
        capacity=payload.capacity,
    )
    for field in ("description", "phone", "email", "address_line", "city", "pincode", "prep_time_min", "capacity"):
        value = getattr(payload, field)
        if value is not None:
            setattr(restaurant, field, value)
    _apply_pickup_point(restaurant, payload.latitude, payload.longitude, payload.geo_accuracy_m)
    documents = list(payload.documents or [])
    if payload.document_path and payload.document_path not in documents:
        documents.append(payload.document_path)
    ensure_verification_for_owner(
        db,
        user,
        "RESTAURANT",
        payload.document_type or "RESTAURANT_REGISTRATION",
        documents=documents,
    )
    db.commit()
    write_audit(db, request, user, "register", "restaurants", restaurant.id, {"name": restaurant.name})
    return ok(serialize_restaurant(restaurant, detailed=True), 201)


@router.get("/restaurant/mine")
def get_mine(user: CurrentUser, db: Session = Depends(get_db)):
    return ok(serialize_restaurant(my_restaurant(user, db), detailed=True))


@router.patch("/restaurant/mine")
async def patch_mine(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    payload = await read_payload(request, RestaurantPatchIn)
    restaurant = my_restaurant(user, db)
    data = payload.model_dump(exclude_none=True)
    pickup_updated = _apply_pickup_point(
        restaurant, payload.latitude, payload.longitude, payload.geo_accuracy_m
    )
    for key in ("latitude", "longitude", "geo_accuracy_m"):
        data.pop(key, None)
    if pickup_updated:
        data["pickup_point"] = {
            "latitude": restaurant.latitude,
            "longitude": restaurant.longitude,
            "accuracy_m": restaurant.geo_accuracy_m,
        }
    if "config_json" in data:
        current = jloads(restaurant.config_json, {})
        current.update(data.pop("config_json"))
        restaurant.config_json = json.dumps(current, ensure_ascii=False)
    for key, value in data.items():
        if key != "pickup_point":
            setattr(restaurant, key, value)
    db.commit()
    write_audit(db, request, user, "update", "restaurants", restaurant.id, data)
    return ok(serialize_restaurant(restaurant, detailed=True))


@router.put("/restaurant/mine/hours")
async def put_hours(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    payload = await read_payload(request, HoursIn)
    restaurant = my_restaurant(user, db)
    for row in list(restaurant.hours):
        db.delete(row)
    db.flush()
    for hour in payload.hours:
        db.add(
            RestaurantHours(
                restaurant_id=restaurant.id,
                day_of_week=hour.day_of_week,
                open_time=hour.open_time,
                close_time=hour.close_time,
                is_closed=hour.is_closed,
            )
        )
    db.commit()
    write_audit(db, request, user, "update_hours", "restaurants", restaurant.id, {"count": len(payload.hours)})
    return ok(serialize_restaurant(restaurant, detailed=True))


@router.put("/restaurant/mine/holidays")
async def put_holidays(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    payload = await read_payload(request, HolidaysIn)
    restaurant = my_restaurant(user, db)
    for row in list(restaurant.holidays):
        db.delete(row)
    db.flush()
    for holiday in payload.holidays:
        db.add(
            RestaurantHoliday(
                restaurant_id=restaurant.id, date=holiday.date, reason=holiday.reason
            )
        )
    db.commit()
    write_audit(db, request, user, "update_holidays", "restaurants", restaurant.id, {"count": len(payload.holidays)})
    return ok(serialize_restaurant(restaurant, detailed=True))


@router.post("/restaurant/mine/toggle")
def toggle_restaurant(payload: ToggleIn, request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    setattr(restaurant, payload.field, payload.value)
    db.commit()
    write_audit(db, request, user, "toggle", "restaurants", restaurant.id, {payload.field: payload.value})
    return ok(serialize_restaurant(restaurant))


@router.get("/restaurant/mine/orders")
def restaurant_orders(
    user: CurrentUser, status: str | None = None, page: int = 1, limit: int = 20, db: Session = Depends(get_db)
):
    restaurant = my_restaurant(user, db)
    # Orders stay invisible to the restaurant until an authorized admin approves them.
    stmt = select(Order).where(
        Order.restaurant_id == restaurant.id,
        Order.status != "PENDING_APPROVAL",
    )
    if status:
        stmt = stmt.where(Order.status == status.upper())
    total = len(db.scalars(stmt).all())
    rows = db.scalars(
        stmt.order_by(Order.created_at.desc()).offset((max(1, page) - 1) * limit).limit(min(100, limit))
    ).all()
    return ok(
        {
            "items": [serialize_order(row, db) for row in rows],
            "total": total,
            "page": max(1, page),
        }
    )


def _scoped_order(db: Session, order_id: int, user: User) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise AppError("NOT_FOUND", "That order isn't on the pass.", 404)
    if order.restaurant_id is None or order.status == "PENDING_APPROVAL":
        raise AppError("NOT_FOUND", "That order isn't on the pass.", 404)
    # A read permission alone must never authorize a kitchen write.
    if order.restaurant_id not in restaurant_scope_ids(user) and not has_permission(user, "orders.manage"):
        raise AppError(
            "FORBIDDEN",
            "That restaurant belongs to a different kitchen. Your spoon stays here.",
            403,
        )
    return order


@router.get("/restaurant/orders/{order_id}/tracking")
def restaurant_order_tracking(
    order_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    """Kitchen view of its own active delivery only."""
    require_approved(user)
    order = _scoped_order(db, order_id, user)
    return tracking_http_response(db, order, request)


@router.post("/orders/{order_id}/prepare")
def prepare_order(order_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    order = _scoped_order(db, order_id, user)
    transition_order(db, order, "PREPARING", user, "Preparing")
    return ok(serialize_order(order, db))


@router.post("/orders/{order_id}/ready")
def ready_order(order_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    order = _scoped_order(db, order_id, user)
    transition_order(db, order, "READY_FOR_PICKUP", user, "Ready for pickup")
    return ok(serialize_order(order, db))


# ---------------------------------------------------------------------------
# Menu management
# ---------------------------------------------------------------------------
@router.post("/restaurant/mine/uploads/images")
async def upload_menu_image(
    request: Request,
    user: CurrentUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Store a validated menu image for the signed-in kitchen. No fake uploads."""
    restaurant = my_restaurant(user, db)
    path = save_upload(file, "images", IMAGE_EXTS, "image/")
    url = public_path(path)
    db.flush()
    write_audit(db, request, user, "upload_menu_image", "restaurants", restaurant.id, {"url": url})
    db.commit()
    return ok({"path": path, "url": url}, 201)


@router.get("/restaurant/mine/categories")
def list_categories(user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    rows = db.query(Category).filter(Category.restaurant_id == restaurant.id).order_by(Category.sort_order).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.post("/restaurant/mine/categories")
async def create_category(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    payload = await read_payload(request, CategoryIn)
    restaurant = my_restaurant(user, db)
    data = payload.model_dump()
    data["schedule_json"] = json.dumps(data.get("schedule_json") or {}, ensure_ascii=False)
    row = Category(restaurant_id=restaurant.id, **data)
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)


@router.patch("/restaurant/mine/categories/{category_id}")
async def patch_category(
    category_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    restaurant = my_restaurant(user, db)
    row = db.get(Category, category_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That category isn't on your menu.", 404)
    data = (await read_payload(request, CategoryPatchIn)).model_dump(exclude_unset=True)
    if "schedule_json" in data:
        data["schedule_json"] = json.dumps(data["schedule_json"], ensure_ascii=False)
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    return ok(model_dict(row))


@router.post("/restaurant/mine/categories/{category_id}/toggle")
def toggle_category(
    category_id: int, payload: CategoryActiveIn, user: CurrentUser, db: Session = Depends(get_db)
):
    restaurant = my_restaurant(user, db)
    row = db.get(Category, category_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That category isn't on your menu.", 404)
    row.is_active = payload.is_active
    db.commit()
    return ok(model_dict(row))


@router.delete("/restaurant/mine/categories/{category_id}")
def delete_category(category_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    row = db.get(Category, category_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That category isn't on your menu.", 404)
    db.delete(row)
    db.commit()
    return ok(None, 204)


@router.get("/restaurant/mine/items")
def list_items(user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    rows = db.query(Item).filter(Item.restaurant_id == restaurant.id).order_by(Item.sort_order).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.get("/restaurant/mine/items/{item_id}")
def get_item(item_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    row = db.get(Item, item_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That item isn't on your menu.", 404)
    data = model_dict(row)
    data["customization_groups"] = [
        {
            **model_dict(group),
            "options": [model_dict(option) for option in group.options if option.is_available],
        }
        for group in row.groups
    ]
    return ok(data)


@router.patch("/restaurant/mine/items/{item_id}/customizations")
async def save_customizations(
    item_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)
):
    restaurant = my_restaurant(user, db)
    row = db.get(Item, item_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That item isn't on your menu.", 404)
    payload = await read_payload(request, CustomizationsIn)
    for group in list(row.groups):
        db.delete(group)
    db.flush()
    for index, raw in enumerate(payload.customization_groups or []):
        if not isinstance(raw, dict):
            continue
        group = CustomizationGroup(
            item_id=row.id,
            name=str(raw.get("name") or "Options")[:150],
            min_select=max(0, int(raw.get("min_select") or 0)),
            max_select=max(1, min(20, int(raw.get("max_select") or 1))),
            is_required=bool(raw.get("is_required", False)),
            sort_order=index,
        )
        db.add(group)
        db.flush()
        for option_index, option_raw in enumerate(raw.get("options") or []):
            if not isinstance(option_raw, dict) or not str(option_raw.get("name") or "").strip():
                continue
            db.add(
                CustomizationOption(
                    group_id=group.id,
                    name=str(option_raw["name"])[:150],
                    price_cents=max(0, int(option_raw.get("price_cents") or 0)),
                    is_available=bool(option_raw.get("is_available", True)),
                    sort_order=option_index,
                )
            )
    db.commit()
    return ok(
        {
            "customization_groups": [
                {
                    **model_dict(group),
                    "options": [model_dict(option) for option in group.options if option.is_available],
                }
                for group in row.groups
            ]
        }
    )


@router.post("/restaurant/mine/items")
async def create_item(request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    payload = await read_payload(request, ItemIn)
    restaurant = my_restaurant(user, db)
    if payload.category_id is not None:
        category = db.get(Category, payload.category_id)
        if category is None or category.restaurant_id != restaurant.id:
            raise AppError("CATEGORY_INVALID", "That category belongs to another kitchen.", 400)
    row = Item(restaurant_id=restaurant.id, **payload.model_dump())
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)


@router.patch("/restaurant/mine/items/{item_id}")
async def patch_item(item_id: int, request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    row = db.get(Item, item_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That item isn't on your menu.", 404)
    data = (await read_payload(request, ItemPatchIn)).model_dump(exclude_unset=True)
    if data.get("category_id") is not None:
        category = db.get(Category, data["category_id"])
        if category is None or category.restaurant_id != restaurant.id:
            raise AppError("CATEGORY_INVALID", "That category belongs to another kitchen.", 400)
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    return ok(model_dict(row))


@router.delete("/restaurant/mine/items/{item_id}")
def delete_item(item_id: int, user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    row = db.get(Item, item_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That item isn't on your menu.", 404)
    db.delete(row)
    db.commit()
    return ok(None, 204)


@router.post("/restaurant/mine/items/{item_id}/availability")
def set_availability(
    item_id: int, payload: AvailabilityIn, user: CurrentUser, db: Session = Depends(get_db)
):
    restaurant = my_restaurant(user, db)
    row = db.get(Item, item_id)
    if row is None or row.restaurant_id != restaurant.id:
        raise AppError("NOT_FOUND", "That item isn't on your menu.", 404)
    row.is_available = payload.is_available
    db.commit()
    return ok(model_dict(row))


# ---------------------------------------------------------------------------
# Reports, payouts, staff, verifications
# ---------------------------------------------------------------------------
@router.get("/restaurant/mine/reports")
def reports(user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    rows = db.query(Order).filter(Order.restaurant_id == restaurant.id).all()
    by_status: dict[str, int] = {}
    for order in rows:
        by_status[order.status] = by_status.get(order.status, 0) + 1
    revenue = sum(order.total_cents for order in rows if order.status not in ("CANCELLED", "REJECTED"))
    return ok(
        {
            "restaurant_id": restaurant.id,
            "orders_total": len(rows),
            "revenue_cents": revenue,
            "by_status": by_status,
            "average_rating": float(restaurant.avg_rating or 0),
        }
    )


@router.get("/restaurant/mine/payouts")
def payouts(user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    rows = (
        db.query(Payout)
        .filter(Payout.entity_type == "RESTAURANT", Payout.entity_id == restaurant.id)
        .order_by(Payout.created_at.desc())
        .all()
    )
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.get("/restaurant/mine/staff")
def list_staff(user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    rows = db.query(Staff).filter(Staff.restaurant_id == restaurant.id).all()
    return ok(
        {
            "items": [
                {**model_dict(row), "username": row.user.username if row.user else None} for row in rows
            ],
            "total": len(rows),
            "page": 1,
        }
    )


@router.post("/restaurant/mine/staff")
def add_staff(payload: StaffIn, request: Request, user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    target = None
    if payload.user_id:
        target = db.get(User, payload.user_id)
    elif payload.username:
        target = db.query(User).filter(User.username == payload.username.lower()).first()
    if target is None:
        raise AppError("USER_NOT_FOUND", "No such staff account. Ask them to register first.", 404)
    existing = (
        db.query(Staff)
        .filter(
            Staff.restaurant_id == restaurant.id,
            Staff.user_id == target.id,
            Staff.role_code == payload.role_code,
        )
        .first()
    )
    if existing:
        raise AppError("STAFF_EXISTS", "That person already has this role.", 409)
    if not target.is_approved:
        raise AppError(
            "ACCOUNT_PENDING",
            "That account is still in verification. Ask them to finish first.",
            403,
        )
    role_map = {
        "RESTAURANT_ADMIN": "RESTAURANT_ADMIN",
        "ADMIN": "RESTAURANT_ADMIN",
        "RESTAURANT_STAFF": "RESTAURANT_STAFF",
        "MANAGER": "RESTAURANT_STAFF",
        "CHEF": "RESTAURANT_STAFF",
    }
    role_name = role_map.get(str(payload.role_code).upper(), "RESTAURANT_STAFF")
    role = db.query(Role).filter(Role.name == role_name).first()
    if role is None:
        role = Role(name=role_name, description="Restaurant team", is_system=True)
        db.add(role)
        db.flush()
    db.add(
        UserRole(
            user_id=target.id,
            role_id=role.id,
            restaurant_id=restaurant.id,
        )
    )
    row = Staff(
        restaurant_id=restaurant.id,
        user_id=target.id,
        role_code=payload.role_code,
        is_active=True,
    )
    db.add(row)
    db.commit()
    write_audit(db, request, user, "add_staff", "restaurants", restaurant.id, {"user_id": target.id, "role": role_name})
    return ok(model_dict(row), 201)


@router.get("/restaurant/mine/verifications")
def list_verifications(user: CurrentUser, db: Session = Depends(get_db)):
    restaurant = my_restaurant(user, db)
    rows = (
        db.query(Verification)
        .filter(Verification.user_id == user.id, Verification.entity_type == "RESTAURANT")
        .order_by(Verification.created_at.desc())
        .all()
    )
    del restaurant
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.post("/restaurant/mine/verifications")
def create_verification(
    payload: VerificationIn, user: CurrentUser, db: Session = Depends(get_db)
):
    my_restaurant(user, db)
    row = Verification(
        user_id=user.id,
        entity_type="RESTAURANT",
        document_type=payload.document_type,
        document_path=payload.document_path,
        status="PENDING",
        submitted_at=utcnow(),
        note=payload.note,
    )
    db.add(row)
    db.commit()
    return ok(model_dict(row), 201)
