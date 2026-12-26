"""Bounded streaming plain-text reader."""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from typing import BinaryIO

from app.parsing.contracts import (
    FormatParseError,
    ParseCancelledError,
    ParserLimits,
    TextLineRecord,
)


class TextFormatReader:
    """Streams plain-text lines cleanly without loading whole files."""

    name = "text_reader"
    version = "1.0.0"

    def iter_lines(
        self,
        stream: BinaryIO,
        *,
        limits: ParserLimits,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Iterator[TextLineRecord]:
        stream.seek(0)
        text_stream = io.TextIOWrapper(stream, encoding="utf-8", errors="replace", newline="")
        try:
            for line_no, line in enumerate(text_stream, start=1):
                if cancel_check is not None and line_no % 500 == 0 and cancel_check():
                    raise ParseCancelledError("Text parsing cancelled.")
                if line_no > limits.max_rows:
                    raise FormatParseError(
                        f"Text line count exceeds maximum limit ({limits.max_rows})."
                    )
                yield TextLineRecord(
                    line_number=line_no,
                    text=line.replace("\x00", "").rstrip("\r\n"),
                )
        finally:
            text_stream.detach()
