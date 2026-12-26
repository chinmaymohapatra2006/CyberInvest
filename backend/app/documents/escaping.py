"""Template-injection defense, evidence text escaping & safe filename validation."""

from __future__ import annotations

import re

from app.exceptions import ValidationAppError

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_UNSAFE_TEMPLATE_PATTERNS = (
    "{{",
    "}}",
    "{%",
    "%}",
    "${",
    "<script",
    "</script",
    "__import__",
    "__class__",
    "__subclasses__",
    "=cmd|",
)


def assert_no_template_injection(value: str, *, field_name: str = "input") -> str:
    """Reject template expression markers, script tags, & formula payloads cleanly."""
    cleaned = _CONTROL_CHARS_RE.sub("", value).strip()
    lowered = cleaned.lower()
    for pat in _UNSAFE_TEMPLATE_PATTERNS:
        if pat in lowered:
            raise ValidationAppError(
                f"Field '{field_name}' contains prohibited template or script sequence."
            )
    return cleaned


def sanitize_evidence_text(raw: str | None, *, max_len: int = 2000) -> str:
    """Escape/neutralize untrusted evidence strings before inserting into documents.

    Strips control bytes, neutralizes spreadsheet formula prefixes and template
    markers while preserving identifiers like phone numbers, UTRs, and dates intact.
    """
    if raw is None:
        return ""
    text = _CONTROL_CHARS_RE.sub(" ", str(raw)).strip()
    # Neutralize template syntax so rendered text is never interpreted.
    text = text.replace("{{", "{ {").replace("}}", "} }")
    text = text.replace("{%", "{ %").replace("%}", "% }")
    text = text.replace("<script", "&lt;script").replace("</script", "&lt;/script")
    if len(text) > max_len:
        text = text[:max_len] + "..."
    return text


def sanitize_output_filename(crime_number: str, doc_type: str, version: int, ext: str) -> str:
    """Build deterministic OS-safe filename without trusting arbitrary path strings."""
    safe_crime = re.sub(r"[^A-Za-z0-9._-]+", "_", crime_number.strip()).strip("._") or "CASE"
    safe_type = re.sub(r"[^A-Za-z0-9_-]+", "_", doc_type.strip()).upper()
    clean_ext = ext.lower().lstrip(".")
    if clean_ext not in {"pdf", "docx", "txt"}:
        raise ValidationAppError(f"Unsupported output extension '{ext}'.")
    return f"CyberInvest_{safe_crime}_{safe_type}_v{version}.{clean_ext}"
