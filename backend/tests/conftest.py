"""Isolated test database setup. Env vars are set before the app is imported."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

TMP_DIR = Path(tempfile.mkdtemp(prefix="balajibiryani-tests-"))
os.environ["BALAJI_DATABASE_URL"] = f"sqlite:///{TMP_DIR.joinpath('test.db').as_posix()}"
os.environ["BALAJI_JWT_SECRET"] = "test-only-secret-not-for-production-1234567890"
os.environ["BALAJI_ENV"] = "test"

from fastapi.testclient import TestClient  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Item, Restaurant, User  # noqa: E402
from app.seed import seed  # noqa: E402


def unwrap(response, expected: int = 200):
    assert response.status_code == expected, response.text
    payload = response.json()
    assert "data" in payload, payload
    return payload["data"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(client: TestClient, username: str, password: str) -> str:
    return unwrap(
        client.post("/api/v1/auth/login", json={"username": username, "password": password})
    )["access"]


@pytest.fixture(scope="session")
def client():
    seed()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def env(client):
    db = SessionLocal()
    try:
        restaurant = db.query(Restaurant).filter(Restaurant.slug == "balajibiryani-kitchen").one()
        item = db.query(Item).filter(Item.name == "Butter Chicken").one()
        option = item.groups[0].options[0]
        partner = db.query(User).filter(User.username == "delivery").one()
        return {
            "client": client,
            "restaurant_id": restaurant.id,
            "item_id": item.id,
            "option_id": option.id,
            "partner_id": partner.id,
            "owner": login(client, "owner", "Owner@12345"),
            "customer": login(client, "customer", "Customer@12345"),
            "restaurant_token": login(client, "restaurant", "Resto@12345"),
            "delivery": login(client, "delivery", "Delivery@12345"),
        }
    finally:
        db.close()
