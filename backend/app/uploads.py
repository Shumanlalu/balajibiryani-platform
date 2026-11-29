"""Validated file uploads with local storage for development and Vercel Blob in production."""
from __future__ import annotations

import mimetypes
import os
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.config import settings
from app.errors import AppError

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
AUDIO_EXTS = {".mp3", ".ogg", ".wav", ".m4a", ".aac"}
DOC_EXTS = IMAGE_EXTS | {".pdf"}

# Backups contain personal data and must never sit under the public /uploads
# mount. On Vercel this is ephemeral, so Blob private storage is used instead.
PRIVATE_BACKUP_DIR = Path(
    os.environ.get("BALAJI_BACKUP_DIR")
    or (
        "/tmp/balajibiryani-backups"
        if os.getenv("VERCEL")
        else str(Path(__file__).resolve().parent.parent / "data" / "backups")
    )
).resolve()


def _blob_enabled() -> bool:
    """Vercel injects BLOB_STORE_ID when a Blob store is connected to the project."""
    return bool(os.environ.get("BLOB_STORE_ID") or os.environ.get("BALAJI_BLOB_READ_WRITE_TOKEN"))


def _blob_access(access: str | None = None) -> str:
    """Return Blob access mode. Backups always use private objects."""
    return access or os.environ.get("BALAJI_BLOB_ACCESS", "public")


def storage_mode() -> str:
    return "blob" if _blob_enabled() else "local"


def _validate(upload: UploadFile, allowed: set[str], allowed_mime_prefix: str) -> tuple[str, str]:
    if upload is None or not upload.filename:
        raise AppError("UPLOAD_REQUIRED", "Please attach a file.", 400)
    filename = upload.filename.replace("\\", "/").split("/")[-1]
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed:
        raise AppError("UPLOAD_INVALID_TYPE", "That file type won't fit in our thali.", 400)
    content_type = (upload.content_type or "").lower()
    guessed, _ = mimetypes.guess_type(filename)
    if content_type and not content_type.startswith(allowed_mime_prefix):
        raise AppError("UPLOAD_INVALID_TYPE", "That file type won't fit in our thali.", 400)
    if guessed and not guessed.startswith(allowed_mime_prefix):
        raise AppError("UPLOAD_INVALID_TYPE", "That file type won't fit in our thali.", 400)
    return suffix, content_type or guessed or "application/octet-stream"


def _read_limited(upload: UploadFile) -> bytes:
    data = bytearray()
    while True:
        chunk = upload.file.read(64 * 1024)
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > settings.max_upload_bytes:
            raise AppError("UPLOAD_TOO_LARGE", "That file is too heavy. Please use a smaller one.", 400)
    return bytes(data)


def _blob_put(pathname: str, data: bytes, content_type: str, access: str | None = None) -> str:
    from vercel.blob.sync import put_blob

    result = put_blob(
        pathname,
        data,
        access=_blob_access(access),  # type: ignore[arg-type]
        content_type=content_type,
        add_random_suffix=False,
    )
    return result.url


def save_upload(
    upload: UploadFile | None,
    folder: str,
    allowed: set[str],
    allowed_mime_prefix: str,
) -> str:
    if upload is None:
        raise AppError("UPLOAD_REQUIRED", "Please attach a file.", 400)
    suffix, content_type = _validate(upload, allowed, allowed_mime_prefix)
    data = _read_limited(upload)
    name = f"{uuid.uuid4().hex}{suffix}"
    if _blob_enabled():
        return _blob_put(f"{folder}/{name}", data, content_type)
    target_dir = settings.upload_dir / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / name
    target.write_bytes(data)
    return f"{folder}/{name}"


def save_bytes(data: bytes, folder: str, suffix: str, content_type: str) -> str:
    """Store generated files. Backups are always private; uploads stay public."""
    name = f"{uuid.uuid4().hex}{suffix}"
    access = "private" if folder == "backups" else None
    if _blob_enabled():
        return _blob_put(f"{folder}/{name}", data, content_type, access)
    target_dir = PRIVATE_BACKUP_DIR if folder == "backups" else settings.upload_dir / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / name
    target.write_bytes(data)
    return f"{folder}/{name}"


def read_stored_file(path_or_url: str) -> bytes:
    """Read an upload back, whether it lives locally or in Vercel Blob."""
    if path_or_url.startswith(("http://", "https://")):
        from vercel.blob.sync import get_blob

        # Private is tried first so private backups work. Older public uploads
        # remain readable through the fallback.
        try:
            return get_blob(path_or_url, access="private").body  # type: ignore[arg-type]
        except Exception:
            return get_blob(path_or_url, access="public").body  # type: ignore[arg-type]
    candidate = Path(path_or_url)
    if candidate.is_absolute():
        full = candidate
    else:
        relative = path_or_url.lstrip("/")
        full = PRIVATE_BACKUP_DIR / relative if relative.startswith("backups/") else settings.upload_dir / relative
    if not full.is_file():
        raise AppError("NOT_FOUND", "That stored file is gone.", 404)
    return full.read_bytes()


def stored_file_name(path_or_url: str) -> str:
    return path_or_url.replace("\\", "/").split("/")[-1]


def public_path(relative: str) -> str:
    if relative.startswith(("http://", "https://")):
        return relative
    return f"/uploads/{relative.lstrip('/')}"


async def form_text(form) -> dict[str, object]:
    """Turn a multipart form into simple JSON-compatible values."""
    data: dict[str, object] = {}
    for key, value in form.multi_items():
        if isinstance(value, UploadFile):
            continue
        data[key] = value
    for key in ("documents", "options"):
        if key in data and isinstance(data[key], str):
            raw = str(data[key])
            if raw.startswith("["):
                import json

                try:
                    data[key] = json.loads(raw)
                except ValueError:
                    data[key] = [raw]
            else:
                data[key] = [raw]
    return data
