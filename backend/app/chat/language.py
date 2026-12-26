"""Deterministic language-script detection for Tamil, English, and mixed queries.

Preserves original text verbatim without altering identifiers or attempting fake translation.
"""

from __future__ import annotations

import re

_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def detect_message_language(text: str) -> str:
    """Return 'ta', 'en', 'ta-en', or 'unknown' cleanly without altering text."""
    has_tamil = bool(_TAMIL_RE.search(text))
    has_latin = bool(_LATIN_RE.search(text))
    if has_tamil and has_latin:
        return "ta-en"
    if has_tamil:
        return "ta"
    if has_latin:
        return "en"
    return "unknown"
