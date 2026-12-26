"""Tests ensuring operational logger redacts passwords, tokens, DSNs, and case/evidence data."""

from __future__ import annotations

import io
import json

from app.logging import REDACTED, configure_logging, get_logger


def test_logging_redacts_secrets_and_sensitive_context() -> None:
    buffer = io.StringIO()
    configure_logging(level="INFO", log_format="json", stream=buffer)
    logger = get_logger("security_test")

    logger.info(
        "Connecting to postgresql+psycopg://admin:SuperSecret99@127.0.0.1:5432/db "
        "with Bearer tok_abc123XYZ",
        extra={
            "correlation_id": "corr-1234",
            "context": {
                "password": "my_raw_password",
                "db_password": "db_secret_value",
                "evidence_content": "sensitive bank statement row",
                "safe_field": "ok",
            },
        },
    )

    output = buffer.getvalue().strip()
    assert "SuperSecret99" not in output
    assert "tok_abc123XYZ" not in output
    assert "my_raw_password" not in output
    assert "db_secret_value" not in output
    assert "sensitive bank statement row" not in output

    parsed = json.loads(output)
    assert parsed["correlation_id"] == "corr-1234"
    assert parsed["context"]["password"] == REDACTED
    assert parsed["context"]["evidence_content"] == REDACTED
    assert parsed["context"]["safe_field"] == "ok"
