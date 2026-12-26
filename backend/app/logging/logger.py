"""Structured application logging with strict sensitive-data redaction.

Purpose:
    Provides operational diagnostic logging only. This module is NOT the
    tamper-evident investigation audit trail (implemented in a later phase).

Public Interface:
    - configure_logging(level, log_format, stream=None) -> logging.Logger
    - get_logger(name) -> logging.Logger
    - sanitize_text(value) -> str
    - sanitize_mapping(data) -> dict[str, Any]

Security Controls:
    - Redacts credentials in URLs, Bearer tokens, and sensitive dictionary keys.
    - Never logs request bodies, evidence contents, passwords, or session tokens.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, TextIO

REDACTED = "[REDACTED]"

SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "app_secret",
        "token",
        "access_token",
        "refresh_token",
        "session_token",
        "csrf_token",
        "authorization",
        "cookie",
        "set_cookie",
        "dsn",
        "database_url",
        "connection_string",
        "db_password",
        "api_key",
        "evidence_content",
        "case_content",
        "raw_body",
    }
)

_URL_CREDS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:\s/@]+:)([^@\s/]+)(@)")
_BEARER_RE = re.compile(r"(?i)(bearer\s+)([A-Za-z0-9\-._~+/]+=*)")
_KEY_VALUE_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|secret|token|api_key|dsn|database_url)\s*([=:])\s*([^\s,;]+)"
)


def sanitize_text(value: str) -> str:
    """Mask embedded credentials, bearer tokens, and secret key-value patterns."""
    masked = _URL_CREDS_RE.sub(rf"\1{REDACTED}\3", value)
    masked = _BEARER_RE.sub(rf"\1{REDACTED}", masked)
    masked = _KEY_VALUE_SECRET_RE.sub(rf"\1\2{REDACTED}", masked)
    return masked


def sanitize_mapping(data: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively redact sensitive keys and string patterns in structured extras."""
    cleaned: dict[str, Any] = {}
    for key, value in data.items():
        key_lower = str(key).lower()
        if key_lower in SENSITIVE_KEYS or any(
            frag in key_lower for frag in ("password", "secret", "token", "evidence")
        ):
            cleaned[str(key)] = REDACTED
        elif isinstance(value, Mapping):
            cleaned[str(key)] = sanitize_mapping(value)
        elif isinstance(value, (list, tuple)):
            cleaned[str(key)] = [
                sanitize_mapping(item)
                if isinstance(item, Mapping)
                else (sanitize_text(item) if isinstance(item, str) else item)
                for item in value
            ]
        elif isinstance(value, str):
            cleaned[str(key)] = sanitize_text(value)
        else:
            cleaned[str(key)] = value
    return cleaned


class SensitiveDataFilter(logging.Filter):
    """Logging filter that strips sensitive secrets from messages, args, and extras."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_text(arg) if isinstance(arg, str) else arg for arg in record.args
                )
            elif isinstance(record.args, Mapping):
                record.args = sanitize_mapping(record.args)
        extra_context = getattr(record, "context", None)
        if isinstance(extra_context, Mapping):
            record.context = sanitize_mapping(extra_context)
        return True


class JsonLogFormatter(logging.Formatter):
    """Formats operational log records as single-line JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        correlation_id = getattr(record, "correlation_id", None)
        if correlation_id:
            payload["correlation_id"] = str(correlation_id)
        context = getattr(record, "context", None)
        if isinstance(context, Mapping) and context:
            payload["context"] = sanitize_mapping(context)
        return json.dumps(payload, default=str, ensure_ascii=True)


class TextLogFormatter(logging.Formatter):
    """Human-readable structured text formatter for local console development."""

    def format(self, record: logging.LogRecord) -> str:
        corr = getattr(record, "correlation_id", "-")
        return (
            f"{datetime.now(UTC).isoformat()} | {record.levelname:<8} | "
            f"{record.name} | corr={corr} | {record.getMessage()}"
        )


def configure_logging(
    level: str = "INFO",
    log_format: str = "json",
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configure root 'cyberinvest' logger with redaction filter and single handler."""
    root_logger = logging.getLogger("cyberinvest")
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    root_logger.propagate = False

    # Replace existing handlers cleanly so repeated app initialization does not duplicate logs.
    root_logger.handlers.clear()

    handler = logging.StreamHandler(stream or sys.stdout)
    handler.addFilter(SensitiveDataFilter())
    if log_format.lower() == "text":
        handler.setFormatter(TextLogFormatter())
    else:
        handler.setFormatter(JsonLogFormatter())

    root_logger.addHandler(handler)
    return root_logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the 'cyberinvest' namespace."""
    if name.startswith("cyberinvest."):
        return logging.getLogger(name)
    return logging.getLogger(f"cyberinvest.{name}")
