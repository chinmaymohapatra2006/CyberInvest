"""Tests for FastAPI application initialization, middleware headers, and routing."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.main import create_app


def test_app_initializes_without_business_routes() -> None:
    settings = AppSettings(env=AppEnvironment.TEST, db_enabled=False)
    app = create_app(settings=settings)
    paths = {route.path for route in app.routes}
    assert "/api/v1/health" in paths
    assert "/api/v1/health/live" in paths
    assert "/api/v1/health/ready" in paths
    assert "/api/v1/cases" in paths
    # Ensure deferred future endpoints remain absent.
    assert "/api/v1/users" not in paths
    assert "/api/v1/evidence" not in paths


def test_production_mode_disables_swagger_docs() -> None:
    settings = AppSettings(
        env=AppEnvironment.PRODUCTION,
        db_enabled=True,
        db_password="StrongLocalPassword_ForTestOnly_123456",
        app_secret="a" * 40,
    )
    app = create_app(settings=settings)
    assert app.docs_url is None
    assert app.redoc_url is None


def test_security_headers_and_correlation_id_present(
    client_with_memory_db: TestClient,
) -> None:
    resp = client_with_memory_db.get("/api/v1/health/live")
    assert resp.status_code == 200
    assert "X-Correlation-ID" in resp.headers
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Referrer-Policy"] == "no-referrer"
    assert resp.headers["Cache-Control"] == "no-store"
