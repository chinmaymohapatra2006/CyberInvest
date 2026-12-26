"""Tests for health and readiness endpoints without exposing secrets."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.main import create_app


def test_health_reports_ready_with_connected_test_db(
    client_with_memory_db: TestClient,
) -> None:
    resp = client_with_memory_db.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["liveness"] == "alive"
    assert data["readiness"] == "ready"
    assert data["dependencies"]["database"]["status"] == "connected"
    assert "password" not in resp.text.lower()
    assert "sqlite" not in resp.text.lower()


def test_liveness_stays_200_when_db_disabled() -> None:
    app = create_app(AppSettings(env=AppEnvironment.TEST, db_enabled=False))
    with TestClient(app) as client:
        live = client.get("/api/v1/health/live")
        assert live.status_code == 200
        assert live.json()["liveness"] == "alive"

        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["status"] == "degraded"
        assert health.json()["dependencies"]["database"]["status"] == "disabled"

        ready = client.get("/api/v1/health/ready")
        assert ready.status_code == 503


def test_health_never_exposes_connection_string_on_db_failure() -> None:
    secret_pw = "SuperSecretDbPass987654"
    app = create_app(
        AppSettings(
            env=AppEnvironment.TEST,
            db_enabled=True,
            database_url=f"postgresql+psycopg://cyberinvest_app:{secret_pw}@127.0.0.1:59999/nope",
        )
    )
    with TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "degraded"
        assert body["dependencies"]["database"]["status"] == "unavailable"
        assert secret_pw not in resp.text
        assert "postgresql" not in resp.text.lower()
