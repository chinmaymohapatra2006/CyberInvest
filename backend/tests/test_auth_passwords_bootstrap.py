"""Tests for password policy, Argon2id hashing, and concurrency-safe Admin bootstrap."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.exceptions import ConflictAppError, ValidationAppError
from app.main import create_app
from app.security import (
    BootstrapService,
    PasswordService,
    normalize_username,
    validate_password_policy,
)


def _init_sqlite_db(db_path: Path) -> AppSettings:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")
    return AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=True,
        database_url=url,
        bootstrap_token="SetupBootstrapToken_AtLeast24Chars_XYZ",
    )


def test_username_normalization_and_validation() -> None:
    assert normalize_username("  Officer.Jane_01 ") == "officer.jane_01"
    with pytest.raises(ValidationAppError):
        normalize_username("ab")
    with pytest.raises(ValidationAppError):
        normalize_username("bad user!")


def test_password_policy_and_argon2id_verification() -> None:
    validate_password_policy("StrongPass!2026", "officer_one")
    validate_password_policy("correct horse battery staple 99", "officer_one")

    with pytest.raises(ValidationAppError):
        validate_password_policy("Short1!", "officer_one")
    with pytest.raises(ValidationAppError):
        validate_password_policy("A" * 257, "officer_one")
    with pytest.raises(ValidationAppError):
        validate_password_policy("My_officer_one_Pass12!", "officer_one")

    pwd_svc = PasswordService(time_cost=1, memory_cost=16384, parallelism=1)
    hashed = pwd_svc.hash_password("ValidPassphrase!2026")
    assert hashed.startswith("$argon2id$")
    assert pwd_svc.verify_password(hashed, "ValidPassphrase!2026") is True
    assert pwd_svc.verify_password(hashed, "WrongPassword!2026") is False
    assert pwd_svc.verify_password("not-a-valid-hash", "anything") is False


def test_bootstrap_succeeds_once_and_rejects_repeats(tmp_path: Path) -> None:
    settings = _init_sqlite_db(tmp_path / "boot.sqlite")
    app = create_app(settings=settings)
    with TestClient(app) as client:
        status_before = client.get("/api/v1/auth/bootstrap-status").json()
        assert status_before["bootstrap_required"] is True

        bad_tok = client.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "wrong-token",
                "username": "admin_one",
                "display_name": "Primary Admin",
                "password": "AdminStrongPassword!2026",
            },
        )
        assert bad_tok.status_code == 403

        ok_resp = client.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "SetupBootstrapToken_AtLeast24Chars_XYZ",
                "username": "Admin_One",
                "display_name": "Primary Admin",
                "password": "AdminStrongPassword!2026",
            },
        )
        assert ok_resp.status_code == 201
        assert ok_resp.json()["bootstrap_required"] is False

        repeat = client.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "SetupBootstrapToken_AtLeast24Chars_XYZ",
                "username": "admin_two",
                "display_name": "Second Admin",
                "password": "AdminStrongPassword!2026",
            },
        )
        assert repeat.status_code == 409


def test_concurrent_bootstrap_allows_only_one_admin(tmp_path: Path) -> None:
    settings = _init_sqlite_db(tmp_path / "concurrent_boot.sqlite")
    db_mgr = DatabaseManager(settings)
    boot_svc = BootstrapService(
        settings,
        password_service=PasswordService(time_cost=1, memory_cost=8192, parallelism=1),
    )

    def attempt(idx: int) -> str:
        try:
            with db_mgr.session_scope() as session:
                res = boot_svc.bootstrap_initial_admin(
                    session,
                    username=f"admin_{idx}",
                    display_name=f"Admin {idx}",
                    password="AdminStrongPassword!2026",
                )
                return f"OK:{res.username}"
        except ConflictAppError:
            return "CONFLICT"
        except Exception as exc:  # SQLite write-lock contention under concurrent threads
            return f"LOCKED:{type(exc).__name__}"

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(attempt, range(4)))
        successes = [o for o in outcomes if o.startswith("OK:")]
        assert len(successes) == 1
    finally:
        db_mgr.dispose()
