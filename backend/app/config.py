"""Runtime configuration for the Balaji Biryani backend.

All secrets come from the environment (or a local .env file).  The JWT secret
below is *only* a development fallback and is clearly marked as such; set
BALAJI_JWT_SECRET to a long random value in production.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

# Precedence: exported process variables > project .env > backend .env.
# Neither file overrides a value that is already in the process environment.
load_dotenv(PROJECT_DIR / ".env")
load_dotenv(BACKEND_DIR / ".env", override=False)


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default)


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_list(name: str, default: list[str]) -> list[str]:
    raw = os.getenv(name)
    if not raw:
        return list(default)
    return [part.strip() for part in raw.split(",") if part.strip()]


# !! DEVELOPMENT ONLY !!. Never use this value in production. Set
# BALAJI_JWT_SECRET (64+ random characters) before exposing the service.
DEV_JWT_SECRET = "dev-only-insecure-balajibiryani-secret-change-me-3f9a1c7d2e6b4a80"

DEFAULT_CONFIGS: dict[str, object] = {
    "support.phone": "+91 1800 123 4567",
    "support.email": "help@balajibiryani.local",
    "support.contact_url": "/support",
    "fees.delivery_cents": 3000,
    "fees.service_cents": 1500,
    "fees.tax_percent": 5,
    "orders.approval_required": True,
    "orders.auto_approve_below_cents": 0,
    "cancellation.refund_before_prepare_percent": 100,
    "cancellation.refund_after_prepare_percent": 50,
    "delivery.auto_assign": False,
    "delivery.accept_timeout_seconds": 120,
    "location.update_min_seconds": 10,
    "location.stale_after_seconds": 120,
    "location.max_accuracy_m": 200,
    "auth.dev_recovery_tokens": True,
    "auth.min_password_length": 8,
    "maintenance.enabled": False,
    "maintenance.message": "Balaji Biryani is taking a quick chai break. We'll be right back!",
    "payment.methods": ["COD", "MANUAL"],
    "notifications.enabled": True,
    "errors.funny": {
        "ORDER_INVALID_STATE": "That order took a wrong turn at the samosa stand. Let's try another step.",
        "FORBIDDEN": "Sorry, this door is locked. Nice try, though!",
        "UNAUTHORIZED": "Your ticket expired. Please log in again.",
        "RESTAURANT_CLOSED": "The kitchen lights are off. Even chefs need sleep!",
        "VALIDATION_ERROR": "Something looks a little odd in your request. Please check it.",
        "NOT_FOUND": "We searched high and low. Even the cook couldn't find it.",
        "INTERNAL_ERROR": "Our server dropped a spoon. We've been notified.",
    },
    "privacy.retention_days": 365,
}


@dataclass(frozen=True)
class Settings:
    environment: str = field(default_factory=lambda: _env("BALAJI_ENV", "dev"))
    database_url: str = field(
        default_factory=lambda: _env("BALAJI_DATABASE_URL")
        or _env("DATABASE_URL")
        or "sqlite:///./data/balajibiryani.db"
    )
    jwt_secret: str = field(default_factory=lambda: _env("BALAJI_JWT_SECRET", DEV_JWT_SECRET))
    jwt_algorithm: str = field(default_factory=lambda: _env("BALAJI_JWT_ALGORITHM", "HS256"))
    access_token_minutes: int = field(default_factory=lambda: _env_int("BALAJI_ACCESS_MINUTES", 15))
    refresh_token_days: int = field(default_factory=lambda: _env_int("BALAJI_REFRESH_DAYS", 30))
    upload_dir: Path = field(
        default_factory=lambda: Path(
            _env(
                "BALAJI_UPLOAD_DIR",
                "/tmp/balajibiryani-uploads" if os.getenv("VERCEL") else str(BACKEND_DIR / "uploads"),
            )
        ).resolve()
    )
    max_upload_bytes: int = field(default_factory=lambda: _env_int("BALAJI_MAX_UPLOAD_BYTES", 5 * 1024 * 1024))
    cors_origins: list[str] = field(
        default_factory=lambda: _env_list(
            "BALAJI_CORS_ORIGINS",
            [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:8000",
                "http://127.0.0.1:8000",
                "http://10.0.2.2:8000",
            ],
        )
    )
    smtp_host: str = field(default_factory=lambda: _env("BALAJI_SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: _env_int("BALAJI_SMTP_PORT", 587))
    smtp_user: str = field(default_factory=lambda: _env("BALAJI_SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: _env("BALAJI_SMTP_PASSWORD", ""))
    smtp_from: str = field(default_factory=lambda: _env("BALAJI_SMTP_FROM", "noreply@balajibiryani.local"))
    # Free/self-hosted geo services. Public endpoints are conservative defaults;
    # production deployments may point these at their own Nominatim/OSRM instances.
    geocoder_url: str = field(default_factory=lambda: _env("BALAJI_GEOCODER_URL", "https://nominatim.openstreetmap.org").rstrip("/"))
    router_url: str = field(default_factory=lambda: _env("BALAJI_ROUTER_URL", "https://router.project-osrm.org").rstrip("/"))
    geo_user_agent: str = field(
        default_factory=lambda: _env("BALAJI_GEO_USER_AGENT", "BalajiBiryaniPlatform/1.0 (contact: help@balajibiryani.local)")
    )
    geo_timeout_seconds: float = field(default_factory=lambda: _env_float("BALAJI_GEO_TIMEOUT_SECONDS", 6.0))

    @property
    def database_source(self) -> str:
        if _env("BALAJI_DATABASE_URL"):
            return "BALAJI_DATABASE_URL"
        if _env("DATABASE_URL"):
            return "DATABASE_URL"
        return "sqlite-default"

    @property
    def is_prod(self) -> bool:
        return self.environment.strip().lower() in {"prod", "production", "live"}

    @property
    def dev_recovery_default(self) -> bool:
        # Development tokens must never be the default on a public preview.
        public_host = bool(os.getenv("VERCEL"))
        return not self.is_prod and _env_bool("BALAJI_DEV_RECOVERY_TOKENS", not public_host)

    @property
    def jwt_secret_is_dev(self) -> bool:
        return self.jwt_secret == DEV_JWT_SECRET

    @property
    def jwt_secret_is_strong(self) -> bool:
        return not self.jwt_secret_is_dev and len(self.jwt_secret) >= 32


settings = Settings()


def validate_production_settings() -> None:
    """Fail fast instead of silently running production with a weak JWT secret."""
    if not settings.is_prod:
        return
    if settings.jwt_secret_is_dev:
        raise RuntimeError(
            "BALAJI_JWT_SECRET must be set to a long random value when BALAJI_ENV=production."
        )
    if len(settings.jwt_secret) < 32:
        raise RuntimeError("BALAJI_JWT_SECRET must be at least 32 characters in production.")


def default_configs() -> dict[str, object]:
    """Return config defaults with environment-sensitive values resolved."""
    values = dict(DEFAULT_CONFIGS)
    values["auth.dev_recovery_tokens"] = settings.dev_recovery_default
    return values
