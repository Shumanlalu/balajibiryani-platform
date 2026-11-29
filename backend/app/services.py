"""Shared business logic: config, pricing, notifications, order state machine."""
from __future__ import annotations

import hashlib
import json
import logging
import math
import secrets
import threading
import time
from collections import deque
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import default_configs, settings
from app.errors import AppError, config_value, ok
from app.models import (
    Address,
    AuditLog,
    Config,
    Coupon,
    Delivery,
    DeliveryAssignment,
    DeliveryLocation,
    GeocodeCache,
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

logger = logging.getLogger("balajibiryani.location")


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
# Free geocoding / routing proxy and live tracking
# ---------------------------------------------------------------------------
_geo_rate_lock = threading.Lock()
_geo_request_times: deque[float] = deque()


def _geo_throttle() -> None:
    """Stay inside the public Nominatim budget: at most one request per second."""
    with _geo_rate_lock:
        now = time.monotonic()
        while _geo_request_times and now - _geo_request_times[0] >= 1.0:
            _geo_request_times.popleft()
        if _geo_request_times:
            wait = 1.0 - (now - _geo_request_times[0])
            if wait > 0:
                time.sleep(wait)
        _geo_request_times.append(time.monotonic())


def _geo_cache_key(kind: str, key: str) -> str:
    return f"{kind}:{key}"


def _read_geo_cache(db: Session, kind: str, key: str) -> dict[str, Any] | None:
    row = db.query(GeocodeCache).filter(GeocodeCache.cache_key == _geo_cache_key(kind, key)).first()
    if row is None or row.expires_at <= utcnow():
        return None
    value = jloads(row.payload_json, None)
    return value if isinstance(value, dict) else None


def _write_geo_cache(db: Session, kind: str, key: str, payload: dict[str, Any], ttl_seconds: int) -> None:
    cache_key = _geo_cache_key(kind, key)
    row = db.query(GeocodeCache).filter(GeocodeCache.cache_key == cache_key).first()
    expires = utcnow() + timedelta(seconds=ttl_seconds)
    if row is None:
        row = GeocodeCache(kind=kind, cache_key=cache_key, payload_json=jdumps(payload), expires_at=expires)
        db.add(row)
    else:
        row.payload_json = jdumps(payload)
        row.expires_at = expires
        row.kind = kind
    db.commit()


def _geo_get_json(path: str, params: dict[str, Any]) -> Any | None:
    """One identifiable, bounded HTTP GET. Failures return None, never fake data."""
    _geo_throttle()
    headers = {
        "User-Agent": settings.geo_user_agent,
        "Accept": "application/json",
    }
    try:
        with httpx.Client(timeout=settings.geo_timeout_seconds, headers=headers) as client:
            response = client.get(path, params=params)
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Geo provider request failed: %s", type(exc).__name__)
        return None


def _as_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def haversine_m(a: dict[str, float] | None, b: dict[str, float] | None) -> float | None:
    if not a or not b:
        return None
    lat1, lon1 = a["latitude"], a["longitude"]
    lat2, lon2 = b["latitude"], b["longitude"]
    radius = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * radius * math.asin(min(1.0, math.sqrt(h))), 1)


def _point(lat: Any, lng: Any) -> dict[str, float] | None:
    latitude, longitude = _as_float(lat), _as_float(lng)
    if latitude is None or longitude is None:
        return None
    if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    return {"latitude": latitude, "longitude": longitude}


def _address_part(address: dict[str, Any], *keys: str) -> str | None:
    for key in keys:
        value = address.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _geo_result(payload: dict[str, Any]) -> dict[str, Any] | None:
    point = _point(payload.get("lat"), payload.get("lon"))
    if point is None:
        return None
    display = payload.get("display_name")
    display = display.strip() if isinstance(display, str) else ""
    address_raw = payload.get("address")
    address_raw = address_raw if isinstance(address_raw, dict) else {}
    address = {
        key: value
        for key in ("house_number", "road", "suburb", "neighbourhood", "city", "town", "village",
                    "district", "state", "postcode", "country")
        if (value := _address_part(address_raw, key)) is not None
    }
    return {
        "found": bool(display),
        "display_name": display,
        "address": address,
        **point,
        "source": "openstreetmap-nominatim",
    }


def geo_reverse(db: Session, latitude: float, longitude: float, zoom: int = 18) -> dict[str, Any]:
    point = _point(latitude, longitude)
    if point is None:
        return {"found": False, "display_name": "", "address": {}, "source": "invalid"}
    zoom = max(0, min(20, int(zoom)))
    key = f"{point['latitude']:.6f}:{point['longitude']:.6f}:{zoom}"
    cached = _read_geo_cache(db, "reverse", key)
    if cached is not None:
        return cached
    params = {
        "format": "jsonv2",
        "lat": point["latitude"],
        "lon": point["longitude"],
        "zoom": zoom,
        "addressdetails": 1,
    }
    raw = _geo_get_json(f"{settings.geocoder_url}/reverse", params)
    result = _geo_result(raw or {})
    if result is None:
        result = {"found": False, "display_name": "", "address": {}, **point,
                  "source": "unavailable"}
    _write_geo_cache(db, "reverse", key, result, 7 * 24 * 3600 if result["found"] else 600)
    return result


def geo_search(
    db: Session,
    query: str,
    latitude: float | None = None,
    longitude: float | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    query = (query or "").strip()
    if len(query) < 2:
        return []
    limit = max(1, min(10, int(limit)))
    center = _point(latitude, longitude) if latitude is not None and longitude is not None else None
    parts = [f"{query}", f"{limit}", f"{center['latitude']:.5f}" if center else "-"]
    key = "|".join(parts)
    cached = _read_geo_cache(db, "search", key)
    if cached is not None:
        items = cached.get("items")
        return items if isinstance(items, list) else []
    params: dict[str, Any] = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": limit,
    }
    if center:
        # viewbox biases Nominatim towards the current map; bounded=0 keeps
        # India-wide and out-of-view results available when the query is better.
        delta = 2.0
        params["viewbox"] = (
            f"{center['longitude'] - delta},{center['latitude'] + delta},"
            f"{center['longitude'] + delta},{center['latitude'] - delta}"
        )
        params["bounded"] = 0
    raw = _geo_get_json(f"{settings.geocoder_url}/search", params)
    items: list[dict[str, Any]] = []
    if isinstance(raw, list):
        for entry in raw:
            result = _geo_result(entry if isinstance(entry, dict) else {})
            if result is not None:
                items.append(result)
    if center:
        items.sort(key=lambda item: haversine_m(center, item) or float("inf"))
    payload = {"items": items}
    _write_geo_cache(db, "search", key, payload, 7 * 24 * 3600 if items else 600)
    return items


def geo_route(
    db: Session,
    from_lat: float,
    from_lng: float,
    to_lat: float,
    to_lng: float,
) -> dict[str, Any]:
    start, end = _point(from_lat, from_lng), _point(to_lat, to_lng)
    direct = haversine_m(start, end)
    unavailable = {
        "available": False,
        "distance_m": direct,
        "duration_s": None,
        "geometry": None,
        "source": "straight_line_fallback",
    }
    if start is None or end is None:
        return {**unavailable, "distance_m": None}
    key = (
        f"{start['latitude']:.6f},{start['longitude']:.6f};"
        f"{end['latitude']:.6f},{end['longitude']:.6f}"
    )
    cached = _read_geo_cache(db, "route", key)
    if cached is not None:
        return cached
    coords = (
        f"{start['longitude']},{start['latitude']};{end['longitude']},{end['latitude']}"
    )
    raw = _geo_get_json(
        f"{settings.router_url}/route/v1/driving/{coords}",
        {"overview": "full", "geometries": "geojson", "steps": "false"},
    )
    routes = raw.get("routes") if isinstance(raw, dict) else None
    route = routes[0] if isinstance(routes, list) and routes else None
    if isinstance(route, dict):
        geometry = route.get("geometry")
        result = {
            "available": True,
            "distance_m": _as_float(route.get("distance")) or direct,
            "duration_s": _as_float(route.get("duration")),
            "geometry": geometry if isinstance(geometry, dict) else None,
            "source": "osrm",
        }
        _write_geo_cache(db, "route", key, result, 24 * 3600)
        return result
    _write_geo_cache(db, "route", key, unavailable, 3600)
    return unavailable


def _route_key(a: dict[str, float], b: dict[str, float]) -> str:
    return (
        f"{a['latitude']:.6f},{a['longitude']:.6f};"
        f"{b['latitude']:.6f},{b['longitude']:.6f}"
    )


def trip_coordinates(db: Session, order: Order) -> tuple[dict[str, float] | None, dict[str, float] | None]:
    """Pickup and drop coordinates for an order, never invented addresses."""
    delivery = order.delivery
    pickup = None
    drop = None
    if delivery is not None:
        pickup = _point(delivery.pickup_latitude, delivery.pickup_longitude)
        drop = _point(delivery.drop_latitude, delivery.drop_longitude)
    if pickup is None and order.restaurant_id:
        restaurant = db.get(Restaurant, order.restaurant_id)
        if restaurant is not None:
            pickup = _point(restaurant.latitude, restaurant.longitude)
    if drop is None:
        snapshot = jloads(order.address_snapshot_json, {})
        if isinstance(snapshot, dict):
            drop = _point(snapshot.get("latitude"), snapshot.get("longitude"))
        if drop is None and order.address_id:
            address = db.get(Address, order.address_id)
            if address is not None:
                drop = _point(address.latitude, address.longitude)
    return pickup, drop


def snapshot_trip_coordinates(db: Session, order: Order) -> None:
    """Freeze operational pickup/drop coordinates when a partner accepts."""
    if order.delivery is None:
        return
    pickup, drop = trip_coordinates(db, order)
    delivery = order.delivery
    delivery.pickup_latitude = pickup["latitude"] if pickup else None
    delivery.pickup_longitude = pickup["longitude"] if pickup else None
    delivery.drop_latitude = drop["latitude"] if drop else None
    delivery.drop_longitude = drop["longitude"] if drop else None
    db.flush()


def _cached_route(db: Session, a: dict[str, float] | None, b: dict[str, float] | None,
                  allow_fetch: bool, include_geometry: bool = True) -> dict[str, Any]:
    if a is None or b is None:
        return {
            "available": False,
            "distance_m": None,
            "duration_s": None,
            "geometry": None,
            "source": "unavailable",
        }
    route = _read_geo_cache(db, "route", _route_key(a, b))
    if route is None and allow_fetch:
        route = geo_route(db, a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    if route is None:
        route = {
            "available": False,
            "distance_m": haversine_m(a, b),
            "duration_s": None,
            "geometry": None,
            "source": "unavailable",
        }
    if not include_geometry:
        route = {**route, "geometry": None}
    return route


def _config_number(db: Session, key: str, default: float) -> float:
    try:
        return float(get_config(db, key, default))
    except (TypeError, ValueError):
        return float(default)


def _normalise_recorded_at(value: datetime | None, fallback: datetime) -> datetime:
    if value is None:
        return fallback
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def record_partner_location(db: Session, user: User, assignment: DeliveryAssignment,
                            payload: Any) -> DeliveryLocation:
    """Validate and upsert the single current position for an active delivery."""
    if not user.is_approved or not user.delivery_online:
        raise AppError("LOCATION_INACTIVE", "Go online and accept a delivery before sharing location.", 409)
    if assignment.partner_id != user.id:
        raise AppError("FORBIDDEN", "That assignment belongs to another partner.", 403)
    if assignment.status not in {"ACCEPTED", "ASSIGNED", "PICKED_UP"}:
        raise AppError("LOCATION_INACTIVE", "Location is shared only while a delivery is active.", 409)
    order = db.get(Order, assignment.order_id)
    if order is None:
        raise AppError("NOT_FOUND", "That order is no longer available.", 404)
    if order.status in TERMINAL or order.status in {"FAILED_DELIVERY"}:
        raise AppError("LOCATION_INACTIVE", "This delivery is already closed.", 409)
    max_accuracy = _config_number(db, "location.max_accuracy_m", 200)
    accuracy = payload.accuracy_m
    if accuracy is not None and accuracy > max_accuracy:
        raise AppError(
            "LOCATION_ACCURACY_POOR",
            "GPS signal is too weak to share a reliable position. Move outdoors and try again.",
            400,
            retryable=True,
        )
    now = utcnow()
    min_interval = _config_number(db, "location.update_min_seconds", 10)
    stale_after = _config_number(db, "location.stale_after_seconds", 120)
    recorded_at = _normalise_recorded_at(payload.recorded_at, now)
    if recorded_at > now + timedelta(seconds=60) or recorded_at < now - timedelta(seconds=max(600, stale_after * 3)):
        raise AppError("LOCATION_TIME_INVALID", "The device clock looks wrong. Please try again.", 400)
    current = db.query(DeliveryLocation).filter(DeliveryLocation.order_id == order.id).first()
    if current is not None and (now - current.updated_at).total_seconds() < min_interval:
        raise AppError(
            "LOCATION_TOO_FAST",
            "Location was just updated. We will try again in a few seconds.",
            429,
            retryable=True,
        )
    if current is None:
        current = DeliveryLocation(
            order_id=order.id,
            partner_id=user.id,
            latitude=payload.latitude,
            longitude=payload.longitude,
            accuracy_m=accuracy,
            source=payload.source,
            recorded_at=recorded_at,
            updated_at=now,
            sequence=1,
        )
        db.add(current)
    else:
        current.partner_id = user.id
        current.latitude = payload.latitude
        current.longitude = payload.longitude
        current.accuracy_m = accuracy
        current.source = payload.source
        current.recorded_at = recorded_at
        current.updated_at = now
        current.sequence = (current.sequence or 0) + 1
    db.commit()
    return current


def stop_tracking(db: Session, order_id: int) -> None:
    """Remove the current position; no history is retained."""
    db.query(DeliveryLocation).filter(DeliveryLocation.order_id == order_id).delete(
        synchronize_session=False
    )


def _location_payload(db: Session, row: DeliveryLocation | None) -> dict[str, Any]:
    if row is None:
        return {
            "available": False,
            "latitude": None,
            "longitude": None,
            "accuracy_m": None,
            "source": None,
            "recorded_at": None,
            "age_seconds": None,
            "is_stale": True,
            "is_approximate": False,
            "partner_id": None,
            "partner_name": None,
        }
    now = utcnow()
    stamp = row.recorded_at or row.updated_at
    age = max(0.0, (now - stamp).total_seconds())
    stale_after = _config_number(db, "location.stale_after_seconds", 120)
    partner = db.get(User, row.partner_id)
    return {
        "available": True,
        "latitude": row.latitude,
        "longitude": row.longitude,
        "accuracy_m": row.accuracy_m,
        "source": row.source,
        "recorded_at": iso(stamp),
        "age_seconds": round(age, 1),
        "is_stale": age > stale_after,
        "is_approximate": row.accuracy_m is not None and row.accuracy_m > 100,
        "partner_id": row.partner_id,
        "partner_name": partner.full_name or partner.username if partner else None,
    }


def _order_prep_minutes(db: Session, order: Order) -> int:
    """Kitchen prep is the slowest dish in the order, never less than the kitchen baseline."""
    baseline = order.restaurant.prep_time_min if order.restaurant else 0
    item_ids = [line.item_id for line in order.items if line.item_id is not None]
    if not item_ids:
        return baseline
    item_prep = db.scalar(select(func.max(Item.prep_time_min)).where(Item.id.in_(item_ids))) or 0
    return max(int(baseline), int(item_prep))


def _eta(route: dict[str, Any], location: dict[str, Any], drop: dict[str, float] | None,
         order: Order, db: Session, route_mode: str) -> tuple[int | None, str]:
    if location["available"] and not location["is_stale"] and drop:
        point = _point(location["latitude"], location["longitude"])
        remaining = _cached_route(db, point, drop, route_mode == "auto", include_geometry=False)
        duration = remaining.get("duration_s")
        if remaining.get("available") and duration:
            return max(1, math.ceil(float(duration) / 60)), "route_from_partner"
    duration = route.get("duration_s")
    if route.get("available") and duration:
        prep = 0 if order.status in {"PICKED_UP", "DELIVERED"} else _order_prep_minutes(db, order)
        return max(1, math.ceil((float(duration) + prep * 60) / 60)), "route_plus_prep"
    return None, "unavailable"


def tracking_payload(db: Session, order: Order, *, route_mode: str = "auto",
                     compact: bool = False) -> dict[str, Any]:
    """Scoped, privacy-minimal live tracking view shared by all four clients."""
    delivery = order.delivery
    pickup, drop = trip_coordinates(db, order)
    current = db.query(DeliveryLocation).filter(DeliveryLocation.order_id == order.id).first()
    location = _location_payload(db, current)
    route = _cached_route(db, pickup, drop, route_mode == "auto" and not compact, not compact)
    eta_minutes, eta_basis = _eta(route, location, drop, order, db, route_mode)
    partner = db.get(User, delivery.partner_id) if delivery and delivery.partner_id else None
    return {
        "order_id": order.id,
        "order_public_id": order.public_id,
        "status": order.status,
        "pickup": pickup,
        "drop": drop,
        # Phone numbers are deliberately excluded from polling payloads; the
        # order-scoped /orders/{id}/contact endpoint handles disclosure.
        "partner": (
            {"id": partner.id, "name": partner.full_name or partner.username}
            if partner else None
        ),
        "location": location,
        "route": route,
        "eta_minutes": eta_minutes,
        "eta_basis": eta_basis,
        "server_time": iso(utcnow()),
    }


def _etag_state(value: Any) -> Any:
    """Drop fields that legitimately change on every poll from the ETag."""
    volatile = {"server_time", "age_seconds"}
    if isinstance(value, dict):
        return {key: _etag_state(item) for key, item in value.items() if key not in volatile}
    if isinstance(value, list):
        return [_etag_state(item) for item in value]
    return value


def payload_etag(payload: Any) -> str:
    fingerprint = hashlib.sha256(
        json.dumps(_etag_state(payload), sort_keys=True, default=str).encode("utf-8")
    ).hexdigest()
    return f'"{fingerprint[:24]}"'


def conditional_ok(payload: Any, request: Request, *, extra_headers: dict[str, str] | None = None) -> Response:
    """Shared no-store ETag response so every polling client gets real 304s."""
    headers = {"ETag": payload_etag(payload), "Cache-Control": "no-store"}
    if extra_headers:
        headers.update(extra_headers)
    if request.headers.get("if-none-match") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    return ok(payload, headers=headers)


def tracking_http_response(db: Session, order: Order, request: Request, *,
                           route_mode: str = "auto", compact: bool = False) -> Response:
    return conditional_ok(
        tracking_payload(db, order, route_mode=route_mode, compact=compact), request
    )


def live_deliveries(db: Session) -> list[dict[str, Any]]:
    """Active current positions only; used by the permission-gated admin map."""
    active_statuses = {"APPROVED", "PREPARING", "READY_FOR_PICKUP", "ASSIGNED", "PICKED_UP", "FAILED_DELIVERY"}
    rows = (
        db.query(DeliveryLocation)
        .join(Order, Order.id == DeliveryLocation.order_id)
        .filter(Order.status.in_(active_statuses))
        .order_by(DeliveryLocation.updated_at.desc())
        .all()
    )
    items = []
    for row in rows:
        order = db.get(Order, row.order_id)
        if order is not None:
            items.append(tracking_payload(db, order, route_mode="cached", compact=True))
    return items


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
        "track_stock": bool(item.track_stock),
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

# Once food is with the partner it has already been consumed; never add it back.
RESTOCK_STATUSES = {"PENDING_APPROVAL", "APPROVED", "PREPARING", "READY_FOR_PICKUP", "ASSIGNED"}


def reserve_order_stock(db: Session, lines: list[dict]) -> None:
    """Atomically deduct tracked stock. A failed deduction aborts the whole order."""
    for line in lines:
        if not line.get("track_stock"):
            continue
        updated = (
            db.query(Item)
            .filter(
                Item.id == line["item_id"],
                Item.track_stock.is_(True),
                Item.stock_qty >= line["quantity"],
            )
            .update(
                {Item.stock_qty: Item.stock_qty - line["quantity"]},
                synchronize_session=False,
            )
        )
        if updated != 1:
            raise AppError("OUT_OF_STOCK", "That dish just ran out. The chef sends their regrets.", 400)


def restore_order_stock(db: Session, order: Order) -> None:
    """Return reserved stock when an order is cancelled before pickup."""
    if order.status not in RESTOCK_STATUSES:
        return
    for line in order.items:
        if line.item_id is None:
            continue
        db.query(Item).filter(Item.id == line.item_id, Item.track_stock.is_(True)).update(
            {Item.stock_qty: Item.stock_qty + line.quantity},
            synchronize_session=False,
        )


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
    if to_status in ("CANCELLED", "REJECTED"):
        restore_order_stock(db, order)
    order.status = to_status
    if to_status == "APPROVED":
        order.approved_at = utcnow()
    if to_status == "REJECTED":
        order.rejected_at = utcnow()
    if to_status in TERMINAL or to_status == "FAILED_DELIVERY":
        # Current position only: terminal transitions stop tracking and delete it.
        stop_tracking(db, order.id)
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
