"""Database engine, session dependency and idempotent startup schema setup."""
from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import default_configs, settings
from app.models import Base, Config

_is_sqlite = settings.database_url.startswith("sqlite")

_engine_kwargs: dict = {"pool_pre_ping": True}
if _is_sqlite:
    _engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}

engine = create_engine(settings.database_url, **_engine_kwargs)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - driver hook
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _sqlite_path() -> Path | None:
    url = settings.database_url
    if not url.startswith("sqlite:///"):
        return None
    raw = url[len("sqlite:///") :]
    return Path(raw).resolve()


def _ensure_added_columns() -> None:
    """Add columns introduced after the first release (safe, idempotent).

    create_all() never alters existing tables.  This small migration step keeps
    development databases usable when new optional columns are added.
    """
    if engine.dialect.name != "sqlite":
        return
    additions: dict[str, dict[str, str]] = {
        "users": {
            "preferences_json": "TEXT DEFAULT '{}' NOT NULL",
            "delivery_online": "BOOLEAN DEFAULT 0 NOT NULL",
        },
        "orders": {"note": "TEXT"},
        "order_items": {"line_total_cents": "INTEGER DEFAULT 0 NOT NULL", "note": "TEXT"},
    }
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in additions.items():
            if table not in existing_tables:
                continue
            have = {col["name"] for col in inspector.get_columns(table)}
            for name, ddl in columns.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _seed_default_configs() -> None:
    with SessionLocal() as db:
        changed = False
        for key, value in default_configs().items():
            if db.get(Config, key) is None:
                db.add(
                    Config(
                        key=key,
                        value_json=json.dumps(value, ensure_ascii=False),
                        description=f"Default value for {key}",
                        updated_by=None,
                    )
                )
                changed = True
        if changed:
            db.commit()


def init_db() -> None:
    """Create tables/columns/default configs. Called from the FastAPI startup."""
    path = _sqlite_path()
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    _ensure_added_columns()
    _seed_default_configs()


def reset_for_tests() -> None:
    """Only used by the isolated test suite: drop and re-create everything."""
    Base.metadata.drop_all(bind=engine)
    init_db()
