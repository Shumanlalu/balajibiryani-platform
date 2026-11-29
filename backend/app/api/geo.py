"""Authenticated proxy for free OpenStreetMap geocoding and OSRM routing.

The public endpoints are rate-limited and cached in the backend so Android apps
never call community services directly and no paid API is required.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.security import CurrentUser, check_rate_limit, require_approved
from app.services import geo_reverse, geo_route, geo_search

router = APIRouter(tags=["geo"])


@router.get("/geo/reverse")
def reverse_geocode(
    request: Request,
    user: CurrentUser,
    db: Session = Depends(get_db),
    latitude: float = Query(ge=-90, le=90),
    longitude: float = Query(ge=-180, le=180),
    zoom: int = Query(default=18, ge=0, le=20),
):
    require_approved(user)
    check_rate_limit(f"geo:reverse:{user.id}", limit=60, window_seconds=300)
    return ok(geo_reverse(db, latitude, longitude, zoom))


@router.get("/geo/search")
def search_places(
    request: Request,
    user: CurrentUser,
    db: Session = Depends(get_db),
    q: str = Query(min_length=1, max_length=200),
    latitude: float | None = Query(default=None, ge=-90, le=90),
    longitude: float | None = Query(default=None, ge=-180, le=180),
    limit: int = Query(default=5, ge=1, le=10),
):
    require_approved(user)
    check_rate_limit(f"geo:search:{user.id}", limit=60, window_seconds=300)
    return ok({"items": geo_search(db, q, latitude, longitude, limit)})


@router.get("/geo/route")
def route_between(
    request: Request,
    user: CurrentUser,
    db: Session = Depends(get_db),
    from_lat: float = Query(ge=-90, le=90),
    from_lng: float = Query(ge=-180, le=180),
    to_lat: float = Query(ge=-90, le=90),
    to_lng: float = Query(ge=-180, le=180),
):
    require_approved(user)
    check_rate_limit(f"geo:route:{user.id}", limit=60, window_seconds=300)
    return ok(geo_route(db, from_lat, from_lng, to_lat, to_lng))
