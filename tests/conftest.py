"""
Pytest fixtures for FrostTrack backend tests.

Provides:
  - async_client  — AsyncClient wired to the FastAPI app (no real DB needed)
  - db_session    — AsyncSession pointed at a test database (requires TEST_DATABASE_URL)
  - override_settings — helper to temporarily replace settings values
"""
from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.db.base import Base, get_db
from app.main import app

# ── Async test client (no real DB) ────────────────────────────────────────────

@pytest_asyncio.fixture
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """
    AsyncClient that talks to the FastAPI app in-process.
    No real network or database calls are made unless you inject them.
    """
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        yield client


# ── In-memory SQLite session (for unit tests that need the DB layer) ──────────

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "sqlite+aiosqlite:///:memory:",
)


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Lightweight AsyncSession backed by SQLite in-memory (or a real test DB
    if TEST_DATABASE_URL is set).

    Creates all tables before the test, drops them afterwards.
    """
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


# ── Auth helper ───────────────────────────────────────────────────────────────

@pytest.fixture
def mock_admin_user() -> dict[str, Any]:
    return {"id": "00000000-0000-0000-0000-000000000001", "email": "admin@test.com", "role": "admin"}


@pytest.fixture
def mock_staff_user() -> dict[str, Any]:
    return {"id": "00000000-0000-0000-0000-000000000002", "email": "staff@test.com", "role": "staff"}


@pytest.fixture
def mock_viewer_user() -> dict[str, Any]:
    return {"id": "00000000-0000-0000-0000-000000000003", "email": "viewer@test.com", "role": "viewer"}
