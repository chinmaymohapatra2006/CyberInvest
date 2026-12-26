"""Integration tests verifying frontend-origin CORS, DB readiness, and secret safety."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings, ConfigurationError, load_settings
from app.main import create_app


def test_frontend_origin_cors_and_health_communication() -> None:
    app = create_app(
        AppSettings(
            env=AppEnvironment.TEST,
            db_enabled=True,
            database_url="sqlite+pysqlite:///:memory:",
            allowed_origins=("http://127.0.0.1:5173",),
        )
    )
    with TestClient(app) as client:
        preflight = client.options(
            "/api/v1/health",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

        resp = client.get(
            "/api/v1/health",
            headers={"Origin": "http://127.0.0.1:5173"},
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
        payload = resp.json()
        assert payload["status"] == "ok"
        assert payload["dependencies"]["database"]["status"] == "connected"


def test_disallowed_origin_receives_no_cors_allow_header(
    client_with_memory_db: TestClient,
) -> None:
    resp = client_with_memory_db.get(
        "/api/v1/health",
        headers={"Origin": "https://untrusted.example.com"},
    )
    assert resp.status_code == 200
    assert "access-control-allow-origin" not in resp.headers


def test_invalid_production_config_fails_safely_without_leaking_secret() -> None:
    secret_candidate = "REPLACE_WITH_DO_NOT_LEAK_THIS_999999"
    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(
            environ={
                "CYBERINVEST_ENV": "production",
                "CYBERINVEST_APP_SECRET": secret_candidate,
                "CYBERINVEST_DB_PASSWORD": "ValidPassword123456",
            }
        )
    assert secret_candidate not in str(exc_info.value)
