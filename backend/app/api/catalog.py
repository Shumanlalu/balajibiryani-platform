"""Public catalogue and support configuration endpoints."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.errors import AppError, ok
from app.models import AudioAsset, Banner, Category, Item, Restaurant
from app.services import get_config, model_dict, serialize_restaurant

router = APIRouter(tags=["catalog"])


def _public_restaurant(db: Session, restaurant_id: int) -> Restaurant:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None or restaurant.approval_status != "APPROVED":
        raise AppError("NOT_FOUND", "We couldn't find that restaurant. Maybe it moved?", 404)
    return restaurant


@router.get("/restaurants")
def list_restaurants(
    query: str = "", category: str | None = None, page: int = 1, limit: int = 20, db: Session = Depends(get_db)
):
    page = max(1, page)
    limit = min(100, max(1, limit))
    stmt = select(Restaurant).where(Restaurant.approval_status == "APPROVED")
    if query:
        like = f"%{query}%"
        stmt = stmt.where(
            Restaurant.name.like(like) | Restaurant.city.like(like) | Restaurant.description.like(like)
        )
    if category:
        stmt = stmt.join(Category).where(Category.name.like(f"%{category}%"), Category.is_active.is_(True))
    total = len(db.scalars(stmt).unique().all())
    rows = db.scalars(stmt.order_by(Restaurant.name).offset((page - 1) * limit).limit(limit)).unique().all()
    return ok({"items": [serialize_restaurant(row) for row in rows], "total": total, "page": page})


@router.get("/restaurants/{restaurant_id}")
def restaurant_detail(restaurant_id: int, db: Session = Depends(get_db)):
    return ok(serialize_restaurant(_public_restaurant(db, restaurant_id), detailed=True))


@router.get("/restaurants/{restaurant_id}/menu")
def restaurant_menu(restaurant_id: int, db: Session = Depends(get_db)):
    _public_restaurant(db, restaurant_id)
    categories = (
        db.query(Category)
        .filter(Category.restaurant_id == restaurant_id, Category.is_active.is_(True))
        .order_by(Category.sort_order, Category.id)
        .all()
    )
    items = (
        db.query(Item)
        .filter(Item.restaurant_id == restaurant_id)
        .order_by(Item.sort_order, Item.id)
        .all()
    )
    data = []
    for category in categories:
        entry = model_dict(category)
        entry["items"] = [
            _serialize_item(item)
            for item in items
            if item.category_id == category.id and item.is_available
        ]
        data.append(entry)
    unassigned = [_serialize_item(item) for item in items if item.category_id is None and item.is_available]
    return ok({"categories": data, "items": unassigned, "restaurant_id": restaurant_id})


def _serialize_item(item: Item) -> dict:
    data = model_dict(item)
    data["category_name"] = item.category.name if item.category else ""
    data["customization_groups"] = [
        {
            **model_dict(group),
            "options": [model_dict(option) for option in group.options if option.is_available],
        }
        for group in item.groups
    ]
    return data


@router.get("/categories")
def list_categories(restaurant_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(Category).where(Category.is_active.is_(True))
    if restaurant_id is not None:
        stmt = stmt.where(Category.restaurant_id == restaurant_id)
    rows = db.scalars(stmt.order_by(Category.sort_order, Category.id)).all()
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.get("/banners")
def list_banners(db: Session = Depends(get_db)):
    rows = (
        db.query(Banner)
        .filter(Banner.is_active.is_(True))
        .order_by(Banner.sort_order, Banner.id)
        .all()
    )
    return ok({"items": [model_dict(row) for row in rows], "total": len(rows), "page": 1})


@router.get("/support/config")
def support_config(db: Session = Depends(get_db)):
    return ok(
        {
            "phone": str(get_config(db, "support.phone")),
            "email": str(get_config(db, "support.email")),
            "contact_url": str(get_config(db, "support.contact_url")),
            "errors": get_config(db, "errors.funny", {}),
            "maintenance": {
                "enabled": bool(get_config(db, "maintenance.enabled", False)),
                "message": str(get_config(db, "maintenance.message", "")),
            },
            "payment_methods": get_config(db, "payment.methods", ["COD", "MANUAL"]),
        }
    )


@router.get("/legal")
def legal_documents(db: Session = Depends(get_db)):
    """Public legal content configured by the owner in System Settings."""
    return ok(
        {
            "terms_html": str(get_config(db, "privacy.terms_html", "") or ""),
            "privacy_html": str(get_config(db, "privacy.privacy_html", "") or ""),
            "retention_days": int(get_config(db, "privacy.retention_days", 365) or 365),
        }
    )


@router.get("/audio/{event_code}")
def stream_audio(event_code: str, db: Session = Depends(get_db)):
    asset = db.query(AudioAsset).filter(AudioAsset.event_code == event_code).first()
    if asset is None or not asset.is_enabled:
        raise AppError("NOT_FOUND", "That sound went missing. Check the audio library.", 404)
    if asset.file_path.startswith(("http://", "https://")):
        from app.uploads import read_stored_file

        return Response(read_stored_file(asset.file_path), media_type=asset.mime)
    root = settings.upload_dir.resolve()
    path = Path(asset.file_path)
    path = (path if path.is_absolute() else root / path).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise AppError("NOT_FOUND", "That sound went missing. Check the audio library.", 404)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Audio file missing")
    return FileResponse(path, media_type=asset.mime, filename=path.name)
