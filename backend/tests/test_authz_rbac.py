"""Tests for centralized deny-by-default RBAC, separation of duties, and anti-escalation."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.main import create_app


def _setup_admin_and_io(tmp_path: Path) -> tuple[TestClient, str, str]:
    db_path = tmp_path / "rbac.sqlite"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")

    settings = AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=True,
        database_url=url,
        bootstrap_token="RbacBootstrapToken_AtLeast24Chars",
    )
    app = create_app(settings=settings)
    client = TestClient(app)

    client.post(
        "/api/v1/auth/bootstrap",
        json={
            "setup_token": "RbacBootstrapToken_AtLeast24Chars",
            "username": "chief_admin",
            "display_name": "Chief Admin",
            "password": "AdminStrongPassword!2026",
        },
    )
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"username": "chief_admin", "password": "AdminStrongPassword!2026"},
    )
    admin_csrf = admin_login.json()["csrf_token"]
    io_resp = client.post(
        "/api/v1/admin/accounts",
        json={
            "username": "io_alpha",
            "display_name": "IO Alpha",
            "password": "OfficerStrongPass!2026",
            "role": "IO",
            "require_password_change": False,
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert io_resp.status_code == 201
    return client, admin_csrf, io_resp.json()["id"]


def test_strict_rbac_separation_io_vs_admin_and_direct_api_checks(tmp_path: Path) -> None:
    client, admin_csrf, io_id = _setup_admin_and_io(tmp_path)
    with client:
        # Unauthenticated requests (fresh cookie-less client) rejected with 401.
        anon = TestClient(client.app)
        assert anon.get("/api/v1/io/dashboard").status_code == 401
        assert anon.get("/api/v1/admin/accounts").status_code == 401
        assert anon.get("/api/v1/admin/audit/events").status_code == 401

        # Admin can access Admin routes, MUST receive 403 on all investigation routes.
        assert client.get("/api/v1/admin/accounts").status_code == 200
        assert client.get("/api/v1/admin/audit/events").status_code == 200
        assert client.get("/api/v1/admin/audit/export").status_code == 200
        for inv_path in (
            "/api/v1/io/dashboard",
            "/api/v1/io/cases",
            "/api/v1/io/evidence",
            "/api/v1/io/chat",
            "/api/v1/io/reports",
        ):
            denied = client.get(inv_path)
            assert denied.status_code == 403, f"Admin was not denied on {inv_path}"

        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})

        # Sign in as IO: allowed IO workspace (501 for unimplemented case/evidence/chat/report),
        # MUST receive 403 on all Admin account/audit routes.
        io_login = client.post(
            "/api/v1/auth/login",
            json={"username": "io_alpha", "password": "OfficerStrongPass!2026"},
        )
        assert io_login.status_code == 200
        io_csrf = io_login.json()["csrf_token"]

        io_dash = client.get("/api/v1/io/dashboard")
        assert io_dash.status_code == 200
        assert io_dash.json()["role"] == "IO"
        assert client.get("/api/v1/io/cases").status_code == 200
        assert client.get("/api/v1/io/evidence").status_code == 200
        assert client.get("/api/v1/io/chat").status_code == 501

        # Forged role headers or JSON body fields cannot elevate IO to ADMIN.
        assert (
            client.get(
                "/api/v1/admin/accounts",
                headers={"X-User-Role": "ADMIN", "X-Role": "ADMIN"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/admin/accounts",
                json={
                    "username": "rogue_admin",
                    "display_name": "Rogue",
                    "password": "RoguePassword!2026",
                    "role": "ADMIN",
                },
                headers={"X-CSRF-Token": io_csrf},
            ).status_code
            == 403
        )
        assert client.get("/api/v1/admin/audit/events").status_code == 403
        assert client.get("/api/v1/admin/audit/export").status_code == 403
        assert (
            client.post(
                f"/api/v1/admin/accounts/{io_id}/role",
                json={"new_role": "ADMIN", "reauth_password": "OfficerStrongPass!2026"},
                headers={"X-CSRF-Token": io_csrf},
            ).status_code
            == 403
        )
