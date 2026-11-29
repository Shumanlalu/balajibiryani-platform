"""Pydantic request schemas for the JSON API (SPEC section 5)."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InModel(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class RegisterIn(InModel):
    role: Literal["customer", "restaurant", "delivery"]
    username: str = Field(min_length=3, max_length=60)
    password: str = Field(min_length=8, max_length=200)
    email: str | None = None
    phone: str | None = None
    full_name: str | None = None
    restaurant_name: str | None = None
    documents: list[str] | None = None
    address_line: str | None = None
    city: str | None = None
    pincode: str | None = None

    @field_validator("username")
    @classmethod
    def clean_username(cls, value: str) -> str:
        if not value.isprintable() or any(ch.isspace() for ch in value):
            raise ValueError("username must not contain whitespace")
        return value.lower()

    @field_validator("email")
    @classmethod
    def clean_email(cls, value: str | None) -> str | None:
        return value.strip().lower() if value else None


class LoginIn(InModel):
    username: str
    password: str
    mfa_code: str | None = None


class RefreshIn(InModel):
    refresh: str | None = None


class PasswordForgotIn(InModel):
    username_or_email: str


class PasswordResetIn(InModel):
    recovery_token: str
    new_password: str = Field(min_length=8)


class MfaCodeIn(InModel):
    code: str


class DeleteRequestIn(InModel):
    reason: str


class PasswordChangeIn(InModel):
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=200)


class UserPatchIn(InModel):
    full_name: str | None = None
    avatar_url: str | None = None
    phone: str | None = None
    email: str | None = None
    locale: str | None = None


class PreferencesIn(BaseModel):
    model_config = ConfigDict(extra="allow")


class AddressIn(InModel):
    label: str | None = None
    line1: str
    line2: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None
    instructions: str | None = None
    is_default: bool = False
    # Structured fields + exact confirmed coordinates (all optional for compatibility).
    full_name: str | None = None
    house: str | None = None
    street: str | None = None
    area: str | None = None
    district: str | None = None
    state: str | None = None
    contact: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000)
    location_source: str | None = None
    formatted_address: str | None = None

    @field_validator("latitude", "longitude", "accuracy_m")
    @classmethod
    def finite_coordinate(cls, value: float | None) -> float | None:
        if value is not None and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("coordinate must be finite")
        return value


class AddressPatchIn(InModel):
    label: str | None = None
    line1: str | None = None
    line2: str | None = None
    landmark: str | None = None
    city: str | None = None
    pincode: str | None = None
    instructions: str | None = None
    is_default: bool | None = None
    full_name: str | None = None
    house: str | None = None
    street: str | None = None
    area: str | None = None
    district: str | None = None
    state: str | None = None
    contact: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000)
    location_source: str | None = None
    formatted_address: str | None = None

    @field_validator("latitude", "longitude", "accuracy_m")
    @classmethod
    def finite_coordinate(cls, value: float | None) -> float | None:
        if value is not None and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("coordinate must be finite")
        return value


class CartItemIn(InModel):
    item_id: int
    quantity: int = 1
    options: list[int] = Field(default_factory=list)
    note: str | None = None


class CartItemPatchIn(InModel):
    quantity: int | None = None
    options: list[int] | None = None
    note: str | None = None


class CouponValidateIn(InModel):
    code: str
    restaurant_id: int
    subtotal_cents: int = Field(ge=0)


class QuoteItemIn(InModel):
    item_id: int
    quantity: int = 1
    options: list[int] = Field(default_factory=list)
    note: str | None = None


class QuoteIn(InModel):
    restaurant_id: int
    address_id: int | None = None
    coupon_code: str | None = None
    items: list[QuoteItemIn] = Field(min_length=1)


class OrderCreateIn(InModel):
    address_id: int
    payment_method: Literal["COD", "MANUAL", "MOCK"] = "COD"
    coupon_code: str | None = None
    scheduled_for: datetime | None = None
    note: str | None = None


class CancelIn(InModel):
    reason: str | None = None


class ReviewIn(InModel):
    rating: int = Field(ge=1, le=5)
    comment: str | None = None


class IssueIn(InModel):
    issue_type: Literal["MISSING", "WRONG", "DAMAGED", "DELAY", "OTHER"]
    item_name: str | None = None
    description: str | None = None


class ChatIn(InModel):
    body: str = Field(min_length=1, max_length=2000)


class NotificationReadIn(InModel):
    ids: list[int] | None = None


class SupportTicketIn(InModel):
    category: str = "GENERAL"
    subject: str = Field(min_length=2, max_length=200)
    description: str
    order_id: int | None = None


class TicketMessageIn(InModel):
    message: str = Field(min_length=1)


# ---------------------------------------------------------------------------
# Restaurant / delivery
# ---------------------------------------------------------------------------
class RestaurantRegisterIn(InModel):
    restaurant_name: str
    description: str | None = None
    phone: str | None = None
    email: str | None = None
    address_line: str | None = None
    city: str | None = None
    pincode: str | None = None
    documents: list[str] | None = None
    document_type: str | None = None
    document_path: str | None = None
    prep_time_min: int = 20
    capacity: int = 20
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    geo_accuracy_m: float | None = Field(default=None, ge=0, le=10000)


class RestaurantPatchIn(InModel):
    name: str | None = None
    description: str | None = None
    phone: str | None = None
    email: str | None = None
    address_line: str | None = None
    city: str | None = None
    pincode: str | None = None
    logo_url: str | None = None
    banner_url: str | None = None
    prep_time_min: int | None = None
    capacity: int | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    geo_accuracy_m: float | None = Field(default=None, ge=0, le=10000)
    config_json: dict[str, Any] | None = None


class HourIn(InModel):
    day_of_week: int = Field(ge=0, le=6)
    open_time: str = "09:00"
    close_time: str = "23:00"
    is_closed: bool = False


class HoursIn(InModel):
    hours: list[HourIn]


class HolidayIn(InModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    reason: str | None = None


class HolidaysIn(InModel):
    holidays: list[HolidayIn]


class ToggleIn(InModel):
    field: Literal["is_open", "is_paused", "busy_mode"]
    value: bool


class OnlineIn(InModel):
    online: bool


class CategoryIn(InModel):
    name: str
    description: str | None = None
    image_url: str | None = None
    is_active: bool = True
    schedule_json: dict[str, Any] | None = None
    sort_order: int = 0


class CategoryActiveIn(InModel):
    is_active: bool


class ItemIn(InModel):
    name: str
    description: str | None = None
    price_cents: int = Field(ge=0)
    category_id: int | None = None
    image_url: str | None = None
    is_available: bool = True
    is_vegetarian: bool = False
    track_stock: bool = False
    stock_qty: int = 0
    prep_time_min: int = 10
    sort_order: int = 0


class CategoryPatchIn(InModel):
    name: str | None = None
    description: str | None = None
    image_url: str | None = None
    is_active: bool | None = None
    schedule_json: dict[str, Any] | None = None
    sort_order: int | None = None


class ItemPatchIn(InModel):
    name: str | None = None
    description: str | None = None
    price_cents: int | None = Field(default=None, ge=0)
    category_id: int | None = None
    image_url: str | None = None
    is_available: bool | None = None
    is_vegetarian: bool | None = None
    track_stock: bool | None = None
    stock_qty: int | None = None
    prep_time_min: int | None = None
    sort_order: int | None = None


class CustomizationsIn(InModel):
    customization_groups: list[dict[str, Any]] = []


class AvailabilityIn(InModel):
    is_available: bool


class StaffIn(InModel):
    username: str | None = None
    user_id: int | None = None
    role_code: str = "RESTAURANT_STAFF"


class VerificationIn(InModel):
    document_type: str
    document_path: str | None = None
    note: str | None = None


class DeliveryRegisterIn(InModel):
    full_name: str | None = None
    phone: str | None = None
    documents: list[str] | None = None
    document_type: str | None = None
    document_path: str | None = None
    vehicle_type: str | None = None
    vehicle_number: str | None = None
    city: str | None = None


class DeliveryPatchIn(InModel):
    full_name: str | None = None
    phone: str | None = None
    avatar_url: str | None = None
    vehicle_type: str | None = None


class ReasonIn(InModel):
    reason: str | None = None


class PickupIn(InModel):
    pickup_otp: str | None = None


class DeliveredIn(InModel):
    delivery_otp: str
    proof_note: str | None = None


class FailIn(InModel):
    reason: str


class DeliveryIssueIn(InModel):
    order_id: int
    description: str


class LocationUpdateIn(InModel):
    """A single foreground partner position. Replaces the previous current row."""

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=100000)
    source: Literal["gps", "network", "manual"] = "gps"
    recorded_at: datetime | None = None

    @field_validator("latitude", "longitude", "accuracy_m")
    @classmethod
    def finite_coordinate(cls, value: float | None) -> float | None:
        if value is not None and (value != value or value in (float("inf"), float("-inf"))):
            raise ValueError("coordinate must be finite")
        return value


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------
class RefundIn(InModel):
    amount_cents: int | None = Field(default=None, ge=0)
    reason: str | None = None


class AssignIn(InModel):
    partner_id: int


class ReassignIn(InModel):
    partner_id: int
    reason: str | None = None


class VerifyIn(InModel):
    approve: bool
    note: str | None = None


class RoleIn(InModel):
    name: str
    description: str | None = None


class RolePatchIn(InModel):
    name: str | None = None
    description: str | None = None
    is_system: bool | None = None


class RolePermissionsIn(InModel):
    permission_codes: list[str]


class UserRolesIn(InModel):
    role_codes: list[str]
    restaurant_id: int | None = None
    replace: bool = False


class MaintenanceIn(InModel):
    enabled: bool
    message: str | None = None


class ConfigPatchIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    value: Any


class AudioPatchIn(InModel):
    event_code: str | None = None
    name: str | None = None
    is_enabled: bool | None = None
    volume: int | None = Field(default=None, ge=0, le=100)
