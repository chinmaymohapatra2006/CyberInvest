"""Tests for login abuse protection, enumeration resistance, and Admin account management."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.main import create_app


def _setup_env(tmp_path: Path, *, rate_max: int = 20) -> tuple[TestClient, str, str]:
    db_path = tmp_path / "accounts.sqlite"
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
        login_max_failures=3,
        login_lockout_seconds=300,
        login_rate_limit_max_requests=rate_max,
        bootstrap_token="AccountsBootstrapToken_24PlusChars",
    )
    app = create_app(settings=settings)
    client = TestClient(app)

    client.post(
        "/api/v1/auth/bootstrap",
        json={
            "setup_token": "AccountsBootstrapToken_24PlusChars",
            "username": "main_admin",
            "display_name": "Main Admin",
            "password": "AdminStrongPassword!2026",
        },
    )
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"username": "main_admin", "password": "AdminStrongPassword!2026"},
    )
    admin_csrf = admin_login.json()["csrf_token"]
    io_resp = client.post(
        "/api/v1/admin/accounts",
        json={
            "username": "io_bravo",
            "display_name": "IO Bravo",
            "password": "OfficerStrongPass!2026",
            "role": "IO",
            "require_password_change": False,
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    return client, admin_csrf, io_resp.json()["id"]


def test_lockout_enumeration_resistance_and_recovery(tmp_path: Path) -> None:
    client, admin_csrf, io_id = _setup_env(tmp_path)
    with client:
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})

        # Unknown user vs wrong password produce identical error message & status.
        unknown_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "does_not_exist", "password": "WrongPassword!2026"},
        )
        wrong_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "io_bravo", "password": "WrongPassword!2026"},
        )
        assert unknown_resp.status_code == 401
        assert wrong_resp.status_code == 401
        assert unknown_resp.json()["message"] == wrong_resp.json()["message"]

        # Trigger 3rd failed attempt -> temporary lockout blocks even the correct password.
        for _ in range(2):
            client.post(
                "/api/v1/auth/login",
                json={"username": "io_bravo", "password": "WrongPassword!2026"},
            )
        blocked = client.post(
            "/api/v1/auth/login",
            json={"username": "io_bravo", "password": "OfficerStrongPass!2026"},
        )
        assert blocked.status_code == 401

        # Admin reactivates/resets lockout for recovery.
        admin_login = client.post(
            "/api/v1/auth/login",
            json={"username": "main_admin", "password": "AdminStrongPassword!2026"},
        )
        csrf = admin_login.json()["csrf_token"]
        rec = client.post(
            f"/api/v1/admin/accounts/{io_id}/reactivate",
            headers={"X-CSRF-Token": csrf},
        )
        assert rec.status_code == 200
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})

        ok_io = client.post(
            "/api/v1/auth/login",
            json={"username": "io_bravo", "password": "OfficerStrongPass!2026"},
        )
        assert ok_io.status_code == 200


def test_rate_limiting_blocks_excessive_attempts(tmp_path: Path) -> None:
    client, admin_csrf, _ = _setup_env(tmp_path, rate_max=5)
    with client:
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})
        statuses = [
            client.post(
                "/api/v1/auth/login",
                json={"username": "ghost_user", "password": "WrongPassword!2026"},
            ).status_code
            for _ in range(7)
        ]
        assert 429 in statuses


def test_last_admin_protection_deactivation_and_password_reset_invalidate_sessions(
    tmp_path: Path,
) -> None:
    client, admin_csrf, io_id = _setup_env(tmp_path)
    with client:
        # Look up main_admin id.
        accounts = client.get("/api/v1/admin/accounts").json()
        admin_id = next(a["id"] for a in accounts if a["username"] == "main_admin")

        # Cannot deactivate self / final admin.
        self_deact = client.post(
            f"/api/v1/admin/accounts/{admin_id}/deactivate",
            json={"reauth_password": "AdminStrongPassword!2026"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert self_deact.status_code == 409

        # Cannot demote self.
        self_demote = client.post(
            f"/api/v1/admin/accounts/{admin_id}/role",
            json={"new_role": "IO", "reauth_password": "AdminStrongPassword!2026"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert self_demote.status_code == 409

        # Log in IO in a separate TestClient (isolated cookie jar) to verify session invalidation.
        io_client = TestClient(client.app)
        io_login = io_client.post(
            "/api/v1/auth/login",
            json={"username": "io_bravo", "password": "OfficerStrongPass!2026"},
        )
        assert io_login.status_code == 200
        assert io_client.get("/api/v1/io/dashboard").status_code == 200

        # Admin resets IO password -> invalidates IO's active session and sets must_change_password.
        reset_resp = client.post(
            f"/api/v1/admin/accounts/{io_id}/reset-password",
            json={
                "temporary_password": "TempOfficerPass!2026",
                "reauth_password": "AdminStrongPassword!2026",
            },
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert reset_resp.status_code == 200
        assert reset_resp.json()["must_change_password"] is True
        assert io_client.get("/api/v1/io/dashboard").status_code == 401

        # IO signs in with temp password, then deactivates account -> invalidates again.
        io_login_2 = io_client.post(
            "/api/v1/auth/login",
            json={"username": "io_bravo", "password": "TempOfficerPass!2026"},
        )
        assert io_login_2.status_code == 200
        assert io_login_2.json()["user"]["must_change_password"] is True

        deact = client.post(
            f"/api/v1/admin/accounts/{io_id}/deactivate",
            json={"reauth_password": "AdminStrongPassword!2026"},
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert deact.status_code == 200
        assert io_client.get("/api/v1/io/dashboard").status_code == 401

        # Audit log chain is valid and never exposes passwords or hashes.
        audit_resp = client.get("/api/v1/admin/audit/events")
        assert audit_resp.status_code == 200
        assert audit_resp.json()["chain_valid"] is True
        assert "TempOfficerPass!2026" not in audit_resp.text
        assert "AdminStrongPassword!2026" not in audit_resp.text
        assert "password_hash" not in audit_resp.text
