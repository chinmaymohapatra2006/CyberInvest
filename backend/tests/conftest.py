"""Shared pytest fixtures for isolated backend unit and integration tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.main import create_app


@pytest.fixture()
def test_settings_db_disabled() -> AppSettings:
    """Isolated test settings with database disabled."""
    return AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=False,
        log_level="INFO",
    )


@pytest.fixture()
def test_settings_sqlite_memory() -> AppSettings:
    """Isolated test settings backed by an in-memory SQLite test database."""
    return AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=True,
        database_url="sqlite+pysqlite:///:memory:",
        log_level="INFO",
    )


@pytest.fixture()
def client_with_memory_db(
    test_settings_sqlite_memory: AppSettings,
) -> Iterator[TestClient]:
    """FastAPI TestClient wired to an isolated in-memory test database."""
    app = create_app(settings=test_settings_sqlite_memory)
    with TestClient(app) as client:
        yield client
