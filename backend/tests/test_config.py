"""Tests for configuration validation, environment isolation, and unsafe-config rejection."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import AppEnvironment, ConfigurationError, load_settings


def test_load_settings_defaults_to_loopback_development() -> None:
    settings = load_settings(environ={})
    assert settings.env == AppEnvironment.DEVELOPMENT
    assert settings.host == "127.0.0.1"
    assert settings.db_host == "127.0.0.1"
    assert settings.is_database_configured() is False


def test_load_settings_from_env_file_and_environ_override(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "CYBERINVEST_ENV=test\n"
        "CYBERINVEST_PORT=8123\n"
        "CYBERINVEST_DB_PASSWORD=local_dev_pw_only\n",
        encoding="utf-8",
    )
    settings = load_settings(
        env_file=env_file,
        environ={"CYBERINVEST_PORT": "8234"},
    )
    assert settings.env == AppEnvironment.TEST
    assert settings.port == 8234
    assert settings.is_database_configured() is True


def test_rejects_non_loopback_binding() -> None:
    with pytest.raises(ConfigurationError, match="loopback"):
        load_settings(environ={"CYBERINVEST_HOST": "0.0.0.0"})


def test_rejects_wildcard_cors_origin() -> None:
    with pytest.raises(ConfigurationError, match="Wildcard"):
        load_settings(environ={"CYBERINVEST_ALLOWED_ORIGINS": "*"})


def test_rejects_production_placeholder_secrets() -> None:
    with pytest.raises(ConfigurationError, match="CYBERINVEST_APP_SECRET"):
        load_settings(
            environ={
                "CYBERINVEST_ENV": "production",
                "CYBERINVEST_APP_SECRET": "REPLACE_WITH_REAL_SECRET_1234567890",
                "CYBERINVEST_DB_PASSWORD": "real_local_password_123",
            }
        )


def test_rejects_missing_explicit_env_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_settings(env_file=tmp_path / "missing.env")
