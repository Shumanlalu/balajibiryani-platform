"""Balaji Biryani FastAPI application."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.admin_ui import router as admin_ui_router
from app.bootstrap import ensure_production_owner
from app.api import admin, auth, catalog, customer, delivery, geo, restaurant
from app.config import settings, validate_production_settings
from app.db import SCHEMA_VERSION, SessionLocal, engine, init_db
from app.errors import AppError, ok, register_error_handlers
from app.models import Config
from app.uploads import storage_mode

settings.upload_dir.mkdir(parents=True, exist_ok=True)

CORS_ORIGINS = [
    origin
    for origin in settings.cors_origins
    if not settings.is_prod
    or (urlparse(origin).hostname not in {"localhost", "127.0.0.1"} and not origin.startswith("http://10."))
]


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
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

API_PREFIX = "/api/v1"
for module in (catalog, auth, customer, restaurant, delivery, geo, admin):
    app.include_router(module.router, prefix=API_PREFIX)

# Web admin panel routes are owned by the integrator.
app.include_router(admin_ui_router)

@app.api_route("/uploads/backups/{rest:path}", methods=["GET", "HEAD"], include_in_schema=False)
def block_legacy_backup_download(rest: str):
    """Legacy backups predate private storage; never serve them publicly."""
    raise AppError("NOT_FOUND", "That file isn't available.", 404)


app.mount("/uploads", StaticFiles(directory=str(settings.upload_dir)), name="uploads")
app.mount(
    "/admin-static",
    StaticFiles(directory=str(Path(__file__).resolve().parent / "static")),
    name="admin-static",
)


def _database_reachable() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def _schema_version() -> int | None:
    try:
        with SessionLocal() as db:
            row = db.get(Config, "schema.version")
            return int(row.value_json) if row and row.value_json else None
    except Exception:
        return None


def _health_payload() -> dict:
    parsed = urlparse(settings.database_url)
    db_ok = _database_reachable()
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "balajibiryani",
        "version": "1.0.0",
        "environment": settings.environment,
        "database": {
            "source": settings.database_source,
            "driver": parsed.scheme,
            "host": parsed.hostname,
            "name": Path(parsed.path).name if parsed.path else None,
            "reachable": db_ok,
        },
        "schema_version": _schema_version(),
        "expected_schema_version": SCHEMA_VERSION,
        "storage": storage_mode(),
        "jwt_secret": "configured" if settings.jwt_secret_is_strong else "development",
    }


@app.get("/health", include_in_schema=False)
@app.get(f"{API_PREFIX}/health", tags=["system"])
def health_root():
    return ok(_health_payload())


@app.get("/health/ready", include_in_schema=False)
@app.get(f"{API_PREFIX}/health/ready", tags=["system"])
def health_ready():
    payload = _health_payload()
    return ok(payload, 200 if payload["status"] == "ok" else 503)
