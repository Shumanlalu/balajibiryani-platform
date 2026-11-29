"""Vercel Python entrypoint for the Balaji Biryani API and Super Admin website.

The production application is the same FastAPI app used locally; only the
database and file storage backends are supplied by environment variables.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402

__all__ = ["app"]
