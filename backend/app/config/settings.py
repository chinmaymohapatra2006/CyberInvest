"""Centralized configuration loading and strict validation.

Purpose:
    Loads local environment variables (optionally from an explicit .env file) and
    validates runtime settings for development, test, and production modes.

Public Interface:
    - AppSettings: Immutable validated configuration object.
    - ConfigurationError: Raised when required settings are missing or unsafe.
    - load_settings(env_file=None, environ=None) -> AppSettings

Security & Validation:
    - Never logs or prints secret values (uses Pydantic SecretStr).
    - Enforces loopback-only network binding (127.0.0.1, ::1, localhost).
    - Rejects placeholder secrets or missing DB credentials in production mode.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from dotenv import dotenv_values
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
PLACEHOLDER_MARKERS = ("REPLACE_WITH", "CHANGE_ME", "CHANGEME", "EXAMPLE_SECRET")


class AppEnvironment(str, Enum):
    """Supported execution environments."""

    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogFormat(str, Enum):
    """Supported application log output formats."""

    JSON = "json"
    TEXT = "text"


class ConfigurationError(RuntimeError):
    """Raised when application configuration is missing, malformed, or unsafe."""


class AppSettings(BaseModel):
    """Validated, immutable runtime configuration for CyberInvest AI backend."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    env: AppEnvironment = AppEnvironment.DEVELOPMENT
    app_name: str = Field(default="CyberInvest AI", min_length=1, max_length=100)
    app_version: str = Field(default="0.1.0", min_length=1, max_length=32)

    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000, ge=1024, le=65535)
    allowed_origins: tuple[str, ...] = ("http://127.0.0.1:5173", "http://localhost:5173")

    log_level: str = Field(default="INFO")
    log_format: LogFormat = LogFormat.JSON

    db_enabled: bool = True
    db_host: str = Field(default="127.0.0.1")
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = Field(default="cyberinvest_dev", min_length=1, max_length=128)
    db_user: str = Field(default="cyberinvest_app", min_length=1, max_length=128)
    db_password: SecretStr | None = None
    db_pool_size: int = Field(default=5, ge=1, le=20)
    db_max_overflow: int = Field(default=5, ge=0, le=20)
    database_url: SecretStr | None = None

    app_secret: SecretStr | None = None

    # Authentication, session, and abuse-protection policy
    session_inactivity_lock_seconds: int = Field(default=1800, ge=60, le=86400)
    session_absolute_lifetime_seconds: int = Field(default=43200, ge=300, le=604800)
    login_max_failures: int = Field(default=5, ge=3, le=20)
    login_lockout_seconds: int = Field(default=900, ge=60, le=86400)
    login_rate_limit_window_seconds: int = Field(default=60, ge=10, le=3600)
    login_rate_limit_max_requests: int = Field(default=20, ge=5, le=200)
    cookie_secure: bool = False
    bootstrap_token: SecretStr | None = None

    # Evidence intake & scan safety limits (hardware-bounded for 16 GB RAM)
    evidence_max_file_size_bytes: int = Field(default=536_870_912, ge=1024, le=4_294_967_296)
    evidence_max_total_scan_bytes: int = Field(default=4_294_967_296, ge=1024, le=109_951_162_7776)
    evidence_max_files_per_scan: int = Field(default=10_000, ge=1, le=200_000)
    evidence_max_recursion_depth: int = Field(default=16, ge=1, le=64)
    evidence_max_scan_duration_seconds: int = Field(default=300, ge=5, le=3600)
    evidence_max_concurrent_scans: int = Field(default=2, ge=1, le=8)
    evidence_hash_chunk_size_bytes: int = Field(default=1_048_576, ge=4096, le=16_777_216)

    # Evidence parsing & validation resource limits
    parsing_max_rows_per_file: int = Field(default=500_000, ge=10, le=2_000_000)
    parsing_max_columns: int = Field(default=128, ge=5, le=512)
    parsing_max_xlsx_uncompressed_bytes: int = Field(
        default=268_435_456, ge=65_536, le=2_147_483_648
    )
    parsing_max_xlsx_compression_ratio: int = Field(default=50, ge=5, le=500)
    parsing_batch_insert_size: int = Field(default=2000, ge=100, le=10000)
    parsing_max_concurrent_jobs: int = Field(default=2, ge=1, le=8)
    parsing_max_job_duration_seconds: int = Field(default=600, ge=10, le=3600)

    # Local OCR configuration & safety bounds (offline CPU-only)
    ocr_enabled: bool = True
    ocr_engine: str = Field(default="tesseract", min_length=1, max_length=32)
    ocr_tesseract_cmd: str | None = Field(default=None, max_length=512)
    ocr_tessdata_dir: str | None = Field(default=None, max_length=512)
    ocr_default_languages: str = Field(default="eng", min_length=3, max_length=32)
    ocr_low_confidence_threshold: float = Field(default=65.0, ge=0.0, le=100.0)
    ocr_pdf_render_dpi: int = Field(default=200, ge=72, le=400)
    ocr_max_pdf_pages: int = Field(default=200, ge=1, le=2000)
    ocr_max_image_pixels: int = Field(default=40_000_000, ge=100_000, le=120_000_000)
    ocr_page_timeout_seconds: int = Field(default=30, ge=5, le=300)
    ocr_max_concurrent_jobs: int = Field(default=1, ge=1, le=4)
    ocr_temp_dir: str | None = Field(default=None, max_length=512)

    # Generated documents system-managed output root (strictly separate from evidence folders)
    documents_output_dir: str | None = Field(default=None, max_length=512)

    @field_validator("host", "db_host")
    @classmethod
    def _validate_loopback_host(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in LOOPBACK_HOSTS:
            raise ValueError(
                f"Host '{value}' is not permitted; only loopback addresses are allowed."
            )
        return cleaned

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(f"Unsupported log level: {value}")
        return normalized

    @field_validator("allowed_origins")
    @classmethod
    def _validate_allowed_origins(cls, origins: tuple[str, ...]) -> tuple[str, ...]:
        for origin in origins:
            if origin == "*":
                raise ValueError("Wildcard CORS origin '*' is not allowed.")
            if not (
                origin.startswith("http://127.0.0.1")
                or origin.startswith("http://localhost")
                or origin.startswith("tauri://localhost")
            ):
                raise ValueError(
                    f"Origin '{origin}' is outside local loopback/Tauri trust boundaries."
                )
        return origins

    @model_validator(mode="after")
    def _validate_environment_invariants(self) -> AppSettings:
        if self.env == AppEnvironment.PRODUCTION:
            if not self.db_enabled:
                raise ValueError("Database must be enabled in production environment.")
            secret_val = self.app_secret.get_secret_value() if self.app_secret else ""
            if len(secret_val) < 32 or _contains_placeholder(secret_val):
                raise ValueError(
                    "CYBERINVEST_APP_SECRET must be a strong non-placeholder secret in production."
                )
            if self.database_url is None:
                pwd = self.db_password.get_secret_value() if self.db_password else ""
                if not pwd or _contains_placeholder(pwd):
                    raise ValueError(
                        "Production database password must be set and non-placeholder."
                    )
            else:
                dsn = self.database_url.get_secret_value()
                if _contains_placeholder(dsn):
                    raise ValueError("Database URL contains an unreplaced placeholder.")
        return self

    def resolved_database_url(self) -> str | None:
        """Return SQLAlchemy connection URL if database is enabled, else None.

        Warning: Contains credentials when configured. Never log or return in API responses.
        """
        if not self.db_enabled:
            return None
        if self.database_url is not None:
            raw = self.database_url.get_secret_value().strip()
            return raw if raw else None
        if self.db_password is None:
            return None
        password = self.db_password.get_secret_value()
        if not password or _contains_placeholder(password):
            return None
        user_enc = quote_plus(self.db_user)
        pass_enc = quote_plus(password)
        return (
            f"postgresql+psycopg://{user_enc}:{pass_enc}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    def is_database_configured(self) -> bool:
        """Return True if database is enabled and concrete credentials/URL are available."""
        return self.resolved_database_url() is not None


def _contains_placeholder(value: str) -> bool:
    upper = value.upper()
    return any(marker in upper for marker in PLACEHOLDER_MARKERS)


def _parse_bool(raw: str) -> bool:
    lowered = raw.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"Invalid boolean configuration value: '{raw}'")


def load_settings(
    env_file: Path | str | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppSettings:
    """Load and validate AppSettings from environment variables and optional .env file."""
    merged: dict[str, str] = {}

    if env_file is not None:
        env_path = Path(env_file)
        if not env_path.is_file():
            raise ConfigurationError(f"Specified environment file not found: {env_path}")
        for key, val in dotenv_values(env_path).items():
            if val is not None:
                merged[key] = val
    elif environ is None:
        candidates = (
            Path.cwd() / ".env",
            Path.cwd().parent / ".env",
            Path(__file__).resolve().parents[3] / ".env",
        )
        for candidate in candidates:
            if candidate.is_file():
                for key, val in dotenv_values(candidate).items():
                    if val is not None:
                        merged[key] = val
                break

    source_env = environ if environ is not None else os.environ
    for key, val in source_env.items():
        if key.startswith("CYBERINVEST_"):
            merged[key] = val

    payload: dict[str, Any] = {}
    key_map = {
        "CYBERINVEST_ENV": "env",
        "CYBERINVEST_APP_NAME": "app_name",
        "CYBERINVEST_APP_VERSION": "app_version",
        "CYBERINVEST_HOST": "host",
        "CYBERINVEST_PORT": "port",
        "CYBERINVEST_LOG_LEVEL": "log_level",
        "CYBERINVEST_LOG_FORMAT": "log_format",
        "CYBERINVEST_DB_ENABLED": "db_enabled",
        "CYBERINVEST_DB_HOST": "db_host",
        "CYBERINVEST_DB_PORT": "db_port",
        "CYBERINVEST_DB_NAME": "db_name",
        "CYBERINVEST_DB_USER": "db_user",
        "CYBERINVEST_DB_PASSWORD": "db_password",
        "CYBERINVEST_DB_POOL_SIZE": "db_pool_size",
        "CYBERINVEST_DB_MAX_OVERFLOW": "db_max_overflow",
        "CYBERINVEST_DATABASE_URL": "database_url",
        "CYBERINVEST_APP_SECRET": "app_secret",
        "CYBERINVEST_SESSION_INACTIVITY_LOCK_SECONDS": "session_inactivity_lock_seconds",
        "CYBERINVEST_SESSION_ABSOLUTE_LIFETIME_SECONDS": "session_absolute_lifetime_seconds",
        "CYBERINVEST_LOGIN_MAX_FAILURES": "login_max_failures",
        "CYBERINVEST_LOGIN_LOCKOUT_SECONDS": "login_lockout_seconds",
        "CYBERINVEST_LOGIN_RATE_LIMIT_WINDOW_SECONDS": "login_rate_limit_window_seconds",
        "CYBERINVEST_LOGIN_RATE_LIMIT_MAX_REQUESTS": "login_rate_limit_max_requests",
        "CYBERINVEST_COOKIE_SECURE": "cookie_secure",
        "CYBERINVEST_BOOTSTRAP_TOKEN": "bootstrap_token",
        "CYBERINVEST_EVIDENCE_MAX_FILE_SIZE_BYTES": "evidence_max_file_size_bytes",
        "CYBERINVEST_EVIDENCE_MAX_TOTAL_SCAN_BYTES": "evidence_max_total_scan_bytes",
        "CYBERINVEST_EVIDENCE_MAX_FILES_PER_SCAN": "evidence_max_files_per_scan",
        "CYBERINVEST_EVIDENCE_MAX_RECURSION_DEPTH": "evidence_max_recursion_depth",
        "CYBERINVEST_EVIDENCE_MAX_SCAN_DURATION_SECONDS": "evidence_max_scan_duration_seconds",
        "CYBERINVEST_EVIDENCE_MAX_CONCURRENT_SCANS": "evidence_max_concurrent_scans",
        "CYBERINVEST_EVIDENCE_HASH_CHUNK_SIZE_BYTES": "evidence_hash_chunk_size_bytes",
        "CYBERINVEST_PARSING_MAX_ROWS_PER_FILE": "parsing_max_rows_per_file",
        "CYBERINVEST_PARSING_MAX_COLUMNS": "parsing_max_columns",
        "CYBERINVEST_PARSING_BATCH_INSERT_SIZE": "parsing_batch_insert_size",
        "CYBERINVEST_PARSING_MAX_CONCURRENT_JOBS": "parsing_max_concurrent_jobs",
        "CYBERINVEST_PARSING_MAX_JOB_DURATION_SECONDS": "parsing_max_job_duration_seconds",
        "CYBERINVEST_OCR_ENABLED": "ocr_enabled",
        "CYBERINVEST_OCR_ENGINE": "ocr_engine",
        "CYBERINVEST_OCR_TESSERACT_CMD": "ocr_tesseract_cmd",
        "CYBERINVEST_OCR_TESSDATA_DIR": "ocr_tessdata_dir",
        "CYBERINVEST_OCR_DEFAULT_LANGUAGES": "ocr_default_languages",
        "CYBERINVEST_OCR_LOW_CONFIDENCE_THRESHOLD": "ocr_low_confidence_threshold",
        "CYBERINVEST_OCR_PDF_RENDER_DPI": "ocr_pdf_render_dpi",
        "CYBERINVEST_OCR_MAX_PDF_PAGES": "ocr_max_pdf_pages",
        "CYBERINVEST_OCR_MAX_IMAGE_PIXELS": "ocr_max_image_pixels",
        "CYBERINVEST_OCR_PAGE_TIMEOUT_SECONDS": "ocr_page_timeout_seconds",
        "CYBERINVEST_OCR_MAX_CONCURRENT_JOBS": "ocr_max_concurrent_jobs",
        "CYBERINVEST_OCR_TEMP_DIR": "ocr_temp_dir",
        "CYBERINVEST_DOCUMENTS_OUTPUT_DIR": "documents_output_dir",
    }

    for env_key, field_name in key_map.items():
        if env_key in merged and merged[env_key] != "":
            val = merged[env_key]
            if field_name in {"db_enabled", "cookie_secure", "ocr_enabled"}:
                payload[field_name] = _parse_bool(val)
            else:
                payload[field_name] = val

    if "CYBERINVEST_ALLOWED_ORIGINS" in merged:
        raw_origins = merged["CYBERINVEST_ALLOWED_ORIGINS"].strip()
        if raw_origins:
            payload["allowed_origins"] = tuple(
                part.strip() for part in raw_origins.split(",") if part.strip()
            )
        else:
            payload["allowed_origins"] = ()

    try:
        return AppSettings(**payload)
    except (ValidationError, ValueError) as exc:
        raise ConfigurationError(f"Invalid CyberInvest AI configuration: {exc}") from exc
