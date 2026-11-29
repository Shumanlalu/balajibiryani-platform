"""Balaji Biryani FastAPI application."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.admin_ui import router as admin_ui_router
from app.bootstrap import ensure_production_owner
from app.api import admin, auth, catalog, customer, delivery, restaurant
from app.config import settings, validate_production_settings
from app.db import init_db
from app.errors import ok, register_error_handlers

settings.upload_dir.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_production_settings()
    init_db()
    ensure_production_owner()
    yield


app = FastAPI(
    title="Balaji Biryani API",
    version="1.0.0",
    description="Real food delivery platform backend (FastAPI + SQLAlchemy).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

API_PREFIX = "/api/v1"
for module in (catalog, auth, customer, restaurant, delivery, admin):
    app.include_router(module.router, prefix=API_PREFIX)

# Web admin panel routes are owned by the integrator.
app.include_router(admin_ui_router)

app.mount("/uploads", StaticFiles(directory=str(settings.upload_dir)), name="uploads")
app.mount(
    "/admin-static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "static")),
    name="admin-static",
)


@app.get("/health", include_in_schema=False)
@app.get(f"{API_PREFIX}/health", tags=["system"])
def health_root():
    parsed = urlparse(settings.database_url)
    database = {
        "source": settings.database_source,
        "driver": parsed.scheme,
        "host": parsed.hostname,
        "name": Path(parsed.path).name if parsed.path else None,
    }
    return ok(
        {
            "status": "ok",
            "service": "balajibiryani",
            "version": "1.0.0",
            "environment": settings.environment,
            "database": database,
        }
    )
