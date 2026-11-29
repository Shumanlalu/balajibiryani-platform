"""Idempotent demo seed data.

Run:  python -m app.seed
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from app.config import default_configs, settings
from app.db import SessionLocal, init_db
from app.models import (
    Banner,
    Category,
    Config,
    CustomizationGroup,
    CustomizationOption,
    Coupon,
    Item,
    Permission,
    Restaurant,
    RestaurantHours,
    Role,
    RolePermission,
    User,
    UserRole,
    Verification,
    utcnow,
)
from app.security import hash_password

PERMISSION_CODES = [
    "*",
    "users.view",
    "users.manage",
    "restaurants.view",
    "restaurants.manage",
    "partners.view",
    "partners.manage",
    "orders.view",
    "orders.approve",
    "orders.assign",
    "orders.cancel",
    "refunds.manage",
    "payments.view",
    "payments.manage",
    "coupons.manage",
    "banners.manage",
    "notifications.manage",
    "support.manage",
    "complaints.manage",
    "config.manage",
    "roles.manage",
    "audit.view",
    "analytics.view",
    "backups.manage",
    "maintenance.manage",
    "audio.manage",
    "messages.read",
    "restaurant.staff.manage",
    "payouts.view",
    "payouts.manage",
    "delivery.live_view",
]

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "OWNER": PERMISSION_CODES,
    "CEO": [
        "analytics.view",
        "users.view",
        "restaurants.view",
        "orders.view",
        "config.manage",
        "audit.view",
        "payments.view",
        "delivery.live_view",
    ],
    "SUPPORT": [
        "support.manage",
        "complaints.manage",
        "messages.read",
        "users.view",
        "orders.view",
        "notifications.manage",
    ],
    "FINANCE": [
        "payments.view",
        "payments.manage",
        "refunds.manage",
        "payouts.view",
        "payouts.manage",
        "analytics.view",
    ],
    "OPERATIONS": [
        "orders.view",
        "orders.approve",
        "orders.assign",
        "orders.cancel",
        "restaurants.view",
        "partners.view",
        "delivery.live_view",
    ],
    "RESTAURANT_ADMIN": ["restaurants.manage", "orders.view", "restaurant.staff.manage"],
    "RESTAURANT_STAFF": ["orders.view"],
    "DELIVERY_OPERATIONS": ["partners.view", "partners.manage", "orders.assign", "delivery.live_view"],
    "CUSTOMER": [],
    "DELIVERY_PARTNER": [],
}

CREDENTIALS: list[tuple[str, str, str]] = [
    ("owner", "Owner@12345", "platform owner (all permissions)"),
    ("ceo", "Ceo@12345", "demo company admin"),
    ("support", "Support@12345", "support team"),
    ("restaurant", "Resto@12345", "demo restaurant admin"),
    ("delivery", "Delivery@12345", "demo delivery partner"),
    ("customer", "Customer@12345", "demo customer 1"),
    ("customer2", "Customer@12345", "demo customer 2"),
]


def _role(db: Session, name: str) -> Role:
    role = db.query(Role).filter(Role.name == name).first()
    if role is None:
        role = Role(name=name, description=f"{name} role", is_system=True)
        db.add(role)
        db.flush()
    return role


def _user(
    db: Session,
    username: str,
    password: str,
    full_name: str,
    roles: list[str],
    approved: bool = True,
    restaurant_id: int | None = None,
    phone: str | None = None,
) -> User:
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        user = User(
            public_id=str(uuid.uuid4()),
            username=username,
            password_hash=hash_password(password),
            full_name=full_name,
            email=f"{username}@balajibiryani.local",
            phone=phone or "9876500000",
            is_active=True,
            is_approved=approved,
            onboarding_done=False,
            locale="en",
        )
        db.add(user)
        db.flush()
    for name in roles:
        role = _role(db, name)
        exists = (
            db.query(UserRole)
            .filter(
                UserRole.user_id == user.id,
                UserRole.role_id == role.id,
                UserRole.restaurant_id.is_(restaurant_id)
                if restaurant_id is not None
                else UserRole.restaurant_id.is_(None),
            )
            .first()
        )
        if not exists:
            db.add(UserRole(user_id=user.id, role_id=role.id, restaurant_id=restaurant_id))
    db.flush()
    return user


def seed_baseline() -> None:
    """Create roles, permissions and configs only. Safe for production startup."""
    init_db()
    db = SessionLocal()
    try:
        permissions: dict[str, Permission] = {}
        for code in PERMISSION_CODES:
            row = db.query(Permission).filter(Permission.code == code).first()
            if row is None:
                row = Permission(code=code, description=f"Permission {code}")
                db.add(row)
                db.flush()
            permissions[code] = row
        for name, codes in ROLE_PERMISSIONS.items():
            role = _role(db, name)
            have = {link.permission_id for link in db.query(RolePermission).filter(RolePermission.role_id == role.id).all()}
            for code in codes:
                permission = permissions[code]
                if permission.id not in have:
                    db.add(RolePermission(role_id=role.id, permission_id=permission.id))
        for key, value in default_configs().items():
            if db.get(Config, key) is None:
                db.add(
                    Config(
                        key=key,
                        value_json=json.dumps(value, ensure_ascii=False),
                        description=f"Default for {key}",
                    )
                )
        db.commit()
    finally:
        db.close()


def seed_demo() -> None:
    """Idempotent demo data. Never call this automatically in production."""
    seed_baseline()
    db = SessionLocal()
    try:
        owner = _user(db, "owner", "Owner@12345", "Platform Owner", ["OWNER"])
        _user(db, "ceo", "Ceo@12345", "Company Admin", ["CEO"])
        _user(db, "support", "Support@12345", "Support Agent", ["SUPPORT"])
        restaurant_admin = _user(db, "restaurant", "Resto@12345", "Restaurant Manager", [])
        partner = _user(db, "delivery", "Delivery@12345", "Delivery Partner", ["DELIVERY_PARTNER"])
        partner.delivery_online = True
        _user(db, "customer", "Customer@12345", "Demo Customer", ["CUSTOMER"])
        _user(db, "customer2", "Customer@12345", "Second Customer", ["CUSTOMER"])
        db.flush()

        restaurant = db.query(Restaurant).filter(Restaurant.slug == "balajibiryani-kitchen").first()
        if restaurant is None:
            restaurant = Restaurant(
                owner_user_id=restaurant_admin.id,
                name="Balaji Biryani Kitchen",
                slug="balajibiryani-kitchen",
                description="Warm, home-style Indian food made fresh every day.",
                phone="9876501111",
                email="kitchen@balajibiryani.local",
                address_line="12 Curry Leaf Lane",
                city="Bengaluru",
                pincode="560001",
                approval_status="APPROVED",
                is_open=True,
                is_paused=False,
                busy_mode=False,
                prep_time_min=15,
                capacity=20,
                avg_rating=0,
                verified_at=utcnow(),
            )
            db.add(restaurant)
            db.flush()
            db.add(
                UserRole(
                    user_id=restaurant_admin.id,
                    role_id=_role(db, "RESTAURANT_ADMIN").id,
                    restaurant_id=restaurant.id,
                )
            )
        else:
            restaurant.owner_user_id = restaurant_admin.id
            restaurant.approval_status = "APPROVED"
        if restaurant.latitude is None or restaurant.longitude is None:
            restaurant.latitude = 12.9716
            restaurant.longitude = 77.5946
            restaurant.geo_accuracy_m = 25
            restaurant.geo_updated_at = utcnow()
        restaurant_admin.is_approved = True
        db.flush()

        if db.query(RestaurantHours).filter(RestaurantHours.restaurant_id == restaurant.id).count() == 0:
            for day in range(7):
                db.add(
                    RestaurantHours(
                        restaurant_id=restaurant.id,
                        day_of_week=day,
                        open_time="00:00",
                        close_time="23:59",
                        is_closed=False,
                    )
                )
        db.flush()

        category = db.query(Category).filter(
            Category.restaurant_id == restaurant.id, Category.name == "Mains"
        ).first()
        if category is None:
            category = Category(
                restaurant_id=restaurant.id,
                name="Mains",
                description="Comfort food, straight from the kadai.",
                is_active=True,
                schedule_json="{}",
                sort_order=1,
            )
            db.add(category)
            db.flush()
        menu = [
            ("Butter Chicken", 32000, True, "Tandoori chicken in a silky tomato gravy."),
            ("Paneer Butter Masala", 28000, True, "Soft paneer in a rich, buttery sauce."),
            ("Veg Biryani", 22000, True, "Fragrant rice with garden vegetables."),
            ("Masala Dosa", 18000, True, "Crisp dosa with spiced potato filling."),
            ("Gulab Jamun", 9000, True, "Warm, sweet, and impossible to share."),
        ]
        for name, price, veg, description in menu:
            if db.query(Item).filter(Item.restaurant_id == restaurant.id, Item.name == name).first():
                continue
            item = Item(
                restaurant_id=restaurant.id,
                category_id=category.id,
                name=name,
                description=description,
                price_cents=price,
                is_available=True,
                is_vegetarian=veg,
                track_stock=False,
                stock_qty=0,
                prep_time_min=10,
                sort_order=len(menu) - price % 10,
            )
            db.add(item)
            db.flush()
            if name == "Butter Chicken":
                group = CustomizationGroup(
                    item_id=item.id,
                    name="Spice level",
                    min_select=0,
                    max_select=1,
                    is_required=False,
                    sort_order=1,
                )
                db.add(group)
                db.flush()
                for option_name, option_price in (("Mild", 0), ("Medium", 0), ("Extra spicy", 0)):
                    db.add(
                        CustomizationOption(
                            group_id=group.id,
                            name=option_name,
                            price_cents=option_price,
                            is_available=True,
                            sort_order=1,
                        )
                    )
        db.flush()

        if db.query(Verification).filter(
            Verification.entity_type == "DELIVERY", Verification.user_id == partner.id
        ).count() == 0:
            db.add(
                Verification(
                    user_id=partner.id,
                    entity_type="DELIVERY",
                    document_type="IDENTITY_PROOF",
                    document_path="documents/demo-delivery-id.pdf",
                    status="APPROVED",
                    reviewed_by=owner.id,
                    reviewed_at=utcnow(),
                    submitted_at=utcnow(),
                )
            )

        if db.query(Coupon).filter(Coupon.code == "WELCOME10").first() is None:
            db.add(
                Coupon(
                    code="WELCOME10",
                    type="PERCENT",
                    value=10,
                    min_order_cents=0,
                    max_discount_cents=10000,
                    usage_limit=None,
                    used_count=0,
                    is_active=True,
                    applicable_restaurant_id=None,
                )
            )
        db.flush()

        for title, subtitle, target in (
            ("Dinner, sorted", "Fresh favourites from Balaji Biryani Kitchen", "/restaurants"),
            ("First order? Have a treat", "Use code WELCOME10 for 10% off", "/restaurants"),
        ):
            if db.query(Banner).filter(Banner.title == title).first() is None:
                db.add(
                    Banner(
                        title=title,
                        subtitle=subtitle,
                        image_url="/static/demo-banner.png",
                        target_url=target,
                        is_active=True,
                        sort_order=1,
                    )
                )
        db.commit()
    finally:
        db.close()

    print("Balaji Biryani demo seed complete. Demo credentials:")
    for username, password, description in CREDENTIALS:
        print(f"  {username:<12} / {password:<16} ({description})")


def seed() -> None:
    """Backward-compatible entry point; demo data is opt-in in production."""
    if settings.is_prod and not os.environ.get("SEED_DEMO") == "1":
        seed_baseline()
        print("Production baseline ready. Demo accounts were NOT created.")
        return
    seed_demo()


if __name__ == "__main__":
    seed()
