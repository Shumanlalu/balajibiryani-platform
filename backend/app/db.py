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


SCHEMA_VERSION = 3

# Columns introduced after the first release. create_all() never alters an
# existing table, so these are applied idempotently on both SQLite and Postgres.
# All entries are nullable or carry a safe default: no existing row is rewritten.
COLUMN_ADDITIONS: dict[str, dict[str, dict[str, str]]] = {
    "users": {
        "preferences_json": {"sqlite": "TEXT DEFAULT '{}' NOT NULL", "postgresql": "TEXT DEFAULT '{}' NOT NULL"},
        "delivery_online": {"sqlite": "BOOLEAN DEFAULT 0 NOT NULL", "postgresql": "BOOLEAN DEFAULT false NOT NULL"},
    },
    "orders": {"note": {"sqlite": "TEXT", "postgresql": "TEXT"}},
    "order_items": {
        "line_total_cents": {
            "sqlite": "INTEGER DEFAULT 0 NOT NULL",
            "postgresql": "INTEGER DEFAULT 0 NOT NULL",
        },
        "note": {"sqlite": "TEXT", "postgresql": "TEXT"},
    },
    "addresses": {
        "full_name": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "house": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "street": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "area": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "district": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "state": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "contact": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "latitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "longitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "accuracy_m": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "location_source": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "formatted_address": {"sqlite": "TEXT", "postgresql": "TEXT"},
    },
    "restaurants": {
        "latitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "longitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "geo_accuracy_m": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "geo_updated_at": {"sqlite": "TEXT", "postgresql": "TIMESTAMP"},
    },
    "deliveries": {
        "pickup_latitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "pickup_longitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "drop_latitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "drop_longitude": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "route_distance_m": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "route_duration_s": {"sqlite": "REAL", "postgresql": "DOUBLE PRECISION"},
        "route_source": {"sqlite": "TEXT", "postgresql": "TEXT"},
        "route_fetched_at": {"sqlite": "TEXT", "postgresql": "TIMESTAMP"},
    },
}


def _ensure_added_columns(inspector, conn) -> None:
    dialect = engine.dialect.name
    existing_tables = set(inspector.get_table_names())
    for table, columns in COLUMN_ADDITIONS.items():
        if table not in existing_tables:
            continue
        have = {col["name"] for col in inspector.get_columns(table)}
        for name, variants in columns.items():
            if name not in have:
                ddl = variants.get(dialect, variants["sqlite"])
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}'))


def _ensure_indexes(inspector, conn) -> None:
    existing_tables = set(inspector.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        have = {item["name"] for item in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name in have:
                continue
            columns = ", ".join(f'"{column.name}"' for column in index.columns)
            conn.execute(
                text(f'CREATE INDEX IF NOT EXISTS "{index.name}" ON "{table.name}" ({columns})')
            )


def _relax_legacy_constraints(inspector, conn) -> None:
    """Safe constraint relaxations only; never drops or rewrites data."""
    if "delivery_assignments" not in inspector.get_table_names():
        return
    columns = {item["name"]: item for item in inspector.get_columns("delivery_assignments")}
    partner = columns.get("partner_id")
    if partner is None or partner.get("nullable"):
        return
    if engine.dialect.name == "postgresql":
        conn.execute(text("ALTER TABLE delivery_assignments ALTER COLUMN partner_id DROP NOT NULL"))
    # SQLite cannot alter nullability in place; a table rebuild would risk data,
    # so new SQLite databases use the corrected model and legacy files are left intact.


def _set_schema_version() -> None:
    with SessionLocal() as db:
        row = db.get(Config, "schema.version")
        if row is None:
            db.add(
                Config(
                    key="schema.version",
                    value_json=str(SCHEMA_VERSION),
                    description="Idempotent compatibility migration level",
                    updated_by=None,
                )
            )
        else:
            row.value_json = str(SCHEMA_VERSION)
        db.commit()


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
    """Create tables, apply safe compatibility migrations, seed configs."""
    path = _sqlite_path()
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    inspector = inspect(engine)
    with engine.begin() as conn:
        _ensure_added_columns(inspector, conn)
        _ensure_indexes(inspector, conn)
        _relax_legacy_constraints(inspector, conn)
    _set_schema_version()
    _seed_default_configs()


def reset_for_tests() -> None:
    """Only used by the isolated test suite: drop and re-create everything."""
    Base.metadata.drop_all(bind=engine)
    init_db()
