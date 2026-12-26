"""Tests for centralized error handling and suppression of internal stack traces."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.exceptions import AppError
from app.main import create_app


def test_404_returns_standard_error_schema(client_with_memory_db: TestClient) -> None:
    resp = client_with_memory_db.get("/api/v1/nonexistent")
    assert resp.status_code == 404
    body = resp.json()
    assert body["error_code"] == "NOT_FOUND"
    assert body["correlation_id"]


def test_domain_and_unhandled_exceptions_hide_internal_details() -> None:
    app = create_app(AppSettings(env=AppEnvironment.TEST, db_enabled=False))

    @app.get("/_test/domain-error")
    async def trigger_domain() -> None:
        raise AppError("TEST_ERROR", "Safe user-facing message.", status_code=400)

    @app.get("/_test/crash")
    async def trigger_crash() -> None:
        raise RuntimeError("INTERNAL_SECRET_LEAK_PATH_C:\\private\\db.key")

    with TestClient(app, raise_server_exceptions=False) as client:
        domain_resp = client.get("/_test/domain-error")
        assert domain_resp.status_code == 400
        assert domain_resp.json()["error_code"] == "TEST_ERROR"

        crash_resp = client.get("/_test/crash")
        assert crash_resp.status_code == 500
        crash_json = crash_resp.json()
        assert crash_json["error_code"] == "INTERNAL_SERVER_ERROR"
        assert "INTERNAL_SECRET_LEAK" not in crash_resp.text
        assert "Traceback" not in crash_resp.text
        assert crash_json["correlation_id"]
