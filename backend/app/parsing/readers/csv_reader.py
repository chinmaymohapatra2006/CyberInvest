"""Streaming CSV format reader with encoding fallback and resource bounds."""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterator
from typing import BinaryIO

from app.parsing.contracts import (
    FormatParseError,
    ParseCancelledError,
    ParserLimits,
    TabularRow,
)

# Bound single CSV cell length to prevent memory spikes on malformed files.
MAX_CSV_FIELD_CHARS = 65_536


def _detect_csv_encoding(sample: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            sample.decode(enc)
            return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


class CsvFormatReader:
    """Streams CSV rows without loading entire files into memory."""

    name = "csv_reader"
    version = "1.0.0"

    def iter_rows(
        self,
        stream: BinaryIO,
        *,
        limits: ParserLimits,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Iterator[TabularRow]:
        stream.seek(0)
        sample = stream.read(65_536)
        encoding = _detect_csv_encoding(sample)
        stream.seek(0)

        csv.field_size_limit(MAX_CSV_FIELD_CHARS)
        text_stream = io.TextIOWrapper(stream, encoding=encoding, errors="replace", newline="")
        try:
            reader = csv.reader(text_stream)
            for row_idx, raw_row in enumerate(reader, start=1):
                if cancel_check is not None and row_idx % 500 == 0 and cancel_check():
                    raise ParseCancelledError("CSV parsing cancelled.")
                if row_idx > limits.max_rows:
                    raise FormatParseError(
                        f"CSV row count exceeds maximum allowed limit ({limits.max_rows})."
                    )
                if len(raw_row) > limits.max_columns:
                    raise FormatParseError(
                        f"CSV column count ({len(raw_row)}) exceeds limit ({limits.max_columns})."
                    )
                cleaned = tuple(cell.replace("\x00", "").strip() for cell in raw_row)
                yield TabularRow(row_number=row_idx, cells=cleaned)
        except csv.Error as exc:
            raise FormatParseError(f"Malformed CSV syntax: {exc}") from exc
        finally:
            # Detach wrapper so caller's BinaryIO stays open and reusable if needed.
            text_stream.detach()
