"""Consistent, friendly error envelopes and global exception handlers."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import DEFAULT_CONFIGS
from app.db import SessionLocal
from app.models import Config

logger = logging.getLogger("balajibiryani")

DEFAULT_FUNNY: dict[str, str] = DEFAULT_CONFIGS["errors.funny"]  # type: ignore[assignment]
DEFAULT_SUPPORT = {
    "phone": DEFAULT_CONFIGS["support.phone"],
    "email": DEFAULT_CONFIGS["support.email"],
}


class AppError(Exception):
    """Business error safe to show to clients."""

    def __init__(
        self,
        code: str,
        message: str | None = None,
        status_code: int = 400,
        retryable: bool = False,
    ) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.retryable = retryable


def config_value(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(Config, key)
    if row is None:
        return default
    try:
        import json

        return json.loads(row.value_json)
    except (ValueError, TypeError):
        return default


def support_info(db: Session | None = None) -> dict[str, str]:
    own_db = db is None
    db = db or SessionLocal()
    try:
        phone = config_value(db, "support.phone", DEFAULT_SUPPORT["phone"])
        email = config_value(db, "support.email", DEFAULT_SUPPORT["email"])
        return {
            "phone": str(phone),
            "email": str(email),
        }
    except Exception:  # never let error rendering fail
        logger.exception("Failed to load support config for error envelope")
        return dict(DEFAULT_SUPPORT)
    finally:
        if own_db:
            db.close()


def friendly_message(code: str, db: Session | None = None) -> str:
    own_db = db is None
    db = db or SessionLocal()
    try:
        funny = config_value(db, "errors.funny", {})
        if isinstance(funny, dict) and funny.get(code):
            return str(funny[code])
    except Exception:
        logger.exception("Failed to load funny error messages")
    finally:
        if own_db:
            db.close()
    return DEFAULT_FUNNY.get(
        code, "Something went wrong in the kitchen. Please try again or contact support."
    )


def error_payload(code: str, message: str | None, retryable: bool, db: Session | None = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": message or friendly_message(code, db),
            "retryable": bool(retryable),
            "support": support_info(db),
        }
    }


def ok(data: Any, status_code: int = 200, headers: dict[str, str] | None = None) -> Response:
    if status_code == 204:
        return Response(status_code=204, headers=headers)
    return JSONResponse(content={"data": data}, status_code=status_code, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def _app_error(_request: Request, exc: AppError) -> JSONResponse:
        if exc.status_code >= 500:
            logger.error("Application error %s: %s", exc.code, exc)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(exc.code, exc.message, exc.retryable),
        )

    @app.exception_handler(RequestValidationError)
    def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Do not echo submitted values back; field names only.
        fields: list[str] = []
        for err in exc.errors()[:3]:
            loc = [str(part) for part in err.get("loc", []) if part not in ("body", "query", "path")]
            fields.append(".".join(loc) if loc else "request")
        message = (
            "Please check " + ", ".join(fields) + ". Even perfect biryani needs the right ingredients."
        )
        return JSONResponse(
            status_code=422,
            content=error_payload("VALIDATION_ERROR", message, False),
        )

    @app.exception_handler(StarletteHTTPException)
    def _http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        codes = {401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        code = codes.get(exc.status_code, "HTTP_ERROR")
        message = None if exc.status_code in (401, 403, 404) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(code, message, False),
        )

    @app.exception_handler(Exception)
    def _unexpected(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled backend error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=error_payload("INTERNAL_ERROR", None, True),
        )
