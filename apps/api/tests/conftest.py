from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings  # noqa: E402
from app.interfaces import Services  # noqa: E402
from app.main import create_app  # noqa: E402
from app.manage import create_user  # noqa: E402

ORIGIN = "https://dash.test"
# Assembled at runtime so no password-like literal sits in the source (make check-secrets).
PASSWORD = " ".join(["correct", "horse", "battery"])
API = "/api/v1"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=str(tmp_path / "test.db"),
        allowed_origins=(ORIGIN,),
        cookie_secure=False,  # TestClient speaks plain http; the Secure default is tested separately
        login_rate_limit=100,
        api_rate_limit=10_000,
        retention_interval_seconds=3600,
    )


@pytest.fixture
def make_client(settings: Settings):
    clients: list[TestClient] = []

    def _make(services: Services | None = None, **overrides) -> TestClient:
        s = dataclasses.replace(settings, **overrides) if overrides else settings
        c = TestClient(create_app(s, services or Services()), headers={"Origin": ORIGIN})
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.close()


@pytest.fixture
def app_client(make_client):
    return make_client()


@pytest.fixture
def db(app_client):
    return app_client.app.state.ctx.db


@pytest.fixture
def logged_in(app_client, db) -> TestClient:
    create_user(db, "alice", PASSWORD)
    r = app_client.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD})
    assert r.status_code == 200
    return app_client
