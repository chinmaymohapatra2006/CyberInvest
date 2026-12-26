"""Tests for opaque sessions, rotation, inactivity lock, unlock, and invalidation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.auth_models import UserSessionModel
from app.main import create_app


def _setup_app_with_admin(
    tmp_path: Path, *, inactivity_seconds: int = 1800, abs_seconds: int = 43200
) -> tuple[AppSettings, TestClient]:
    db_path = tmp_path / "sessions.sqlite"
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
        session_inactivity_lock_seconds=inactivity_seconds,
        session_absolute_lifetime_seconds=abs_seconds,
        bootstrap_token="BootstrapToken_Test_12345678901234",
    )
    app = create_app(settings=settings)
    client = TestClient(app)
    resp = client.post(
        "/api/v1/auth/bootstrap",
        json={
            "setup_token": "BootstrapToken_Test_12345678901234",
            "username": "sec_admin",
            "display_name": "Sec Admin",
            "password": "AdminStrongPassword!2026",
        },
    )
    assert resp.status_code == 201
    return settings, client


def test_session_cookie_flags_rotation_csrf_and_logout(tmp_path: Path) -> None:
    _, client = _setup_app_with_admin(tmp_path)
    with client:
        login_resp = client.post(
            "/api/v1/auth/login",
            json={"username": "sec_admin", "password": "AdminStrongPassword!2026"},
        )
        assert login_resp.status_code == 200
        set_cookie = login_resp.headers.get("set-cookie", "")
        assert "HttpOnly" in set_cookie
        assert "SameSite=strict" in set_cookie or "samesite=strict" in set_cookie.lower()
        csrf_1 = login_resp.json()["csrf_token"]
        cookie_1 = client.cookies.get("cyberinvest_session")
        assert csrf_1 and cookie_1

        # Re-login rotates session identifier (fixation protection).
        login_resp_2 = client.post(
            "/api/v1/auth/login",
            json={"username": "sec_admin", "password": "AdminStrongPassword!2026"},
        )
        assert login_resp_2.status_code == 200
        cookie_2 = client.cookies.get("cyberinvest_session")
        csrf_2 = login_resp_2.json()["csrf_token"]
        assert cookie_2 != cookie_1

        # State-changing request without CSRF fails.
        no_csrf = client.post("/api/v1/auth/logout")
        assert no_csrf.status_code == 401

        # Logout with valid CSRF revokes session.
        out = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf_2})
        assert out.status_code == 204

        stale_client = TestClient(client.app)
        stale_client.cookies.set("cyberinvest_session", cookie_2)
        after_out = stale_client.get("/api/v1/admin/accounts")
        assert after_out.status_code == 401


def test_inactivity_lock_polling_does_not_extend_and_unlock_rotates(tmp_path: Path) -> None:
    settings, client = _setup_app_with_admin(tmp_path, inactivity_seconds=120)
    db_mgr = DatabaseManager(settings)
    try:
        with client:
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"username": "sec_admin", "password": "AdminStrongPassword!2026"},
            )
            assert login_resp.status_code == 200
            old_cookie = client.cookies.get("cyberinvest_session")

            # Wind last_activity_at back by 100s; polling /session must NOT reset it.
            with db_mgr.session_scope() as s:
                row = s.execute(
                    select(UserSessionModel).where(UserSessionModel.revoked_at.is_(None))
                ).scalar_one()
                past = datetime.now(UTC) - timedelta(seconds=100)
                row.last_activity_at = past

            poll_resp = client.get("/api/v1/auth/session")
            assert poll_resp.status_code == 200
            assert poll_resp.json()["is_locked"] is False
            refreshed_csrf = poll_resp.json()["csrf_token"]

            with db_mgr.session_scope() as s:
                row = s.execute(
                    select(UserSessionModel).where(UserSessionModel.revoked_at.is_(None))
                ).scalar_one()
                last_act = row.last_activity_at.replace(tzinfo=UTC)
                elapsed = (datetime.now(UTC) - last_act).total_seconds()
                assert elapsed >= 95

            # Wind last_activity_at back past 120s -> protected route returns 423.
            with db_mgr.session_scope() as s:
                row = s.execute(
                    select(UserSessionModel).where(UserSessionModel.revoked_at.is_(None))
                ).scalar_one()
                row.last_activity_at = datetime.now(UTC) - timedelta(seconds=150)

            locked_resp = client.get("/api/v1/admin/accounts")
            assert locked_resp.status_code == 423
            assert locked_resp.json()["error_code"] == "SESSION_LOCKED"

            # Wrong password fails unlock.
            bad_unlock = client.post(
                "/api/v1/auth/unlock",
                json={"password": "WrongPassword!2026"},
                headers={"X-CSRF-Token": refreshed_csrf},
            )
            assert bad_unlock.status_code == 401

            # Correct password unlocks and rotates session cookie.
            good_unlock = client.post(
                "/api/v1/auth/unlock",
                json={"password": "AdminStrongPassword!2026"},
                headers={"X-CSRF-Token": refreshed_csrf},
            )
            assert good_unlock.status_code == 200
            assert good_unlock.json()["is_locked"] is False
            new_cookie = client.cookies.get("cyberinvest_session")
            assert new_cookie != old_cookie

            # Protected route now succeeds again.
            ok_resp = client.get("/api/v1/admin/accounts")
            assert ok_resp.status_code == 200
    finally:
        db_mgr.dispose()


def test_absolute_session_expiration_cannot_be_extended(tmp_path: Path) -> None:
    settings, client = _setup_app_with_admin(tmp_path, inactivity_seconds=1800, abs_seconds=300)
    db_mgr = DatabaseManager(settings)
    try:
        with client:
            client.post(
                "/api/v1/auth/login",
                json={"username": "sec_admin", "password": "AdminStrongPassword!2026"},
            )
            with db_mgr.session_scope() as s:
                row = s.execute(
                    select(UserSessionModel).where(UserSessionModel.revoked_at.is_(None))
                ).scalar_one()
                row.expires_at = datetime.now(UTC) - timedelta(seconds=5)

            expired_resp = client.get("/api/v1/admin/accounts")
            assert expired_resp.status_code == 401
            assert expired_resp.json()["error_code"] == "SESSION_EXPIRED"
    finally:
        db_mgr.dispose()
