"""Streaming read-only XLSX format reader (macro-free, no formula evaluation)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import date, datetime
from typing import BinaryIO

import openpyxl

from app.parsing.contracts import (
    FormatParseError,
    ParseCancelledError,
    ParserLimits,
    TabularRow,
)


def _cell_to_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value).replace("\x00", "").strip()


class XlsxFormatReader:
    """Streams XLSX rows using openpyxl read_only=True, data_only=True."""

    name = "xlsx_reader"
    version = "1.0.0"

    def iter_rows(
        self,
        stream: BinaryIO,
        *,
        limits: ParserLimits,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Iterator[TabularRow]:
        stream.seek(0)
        try:
            wb = openpyxl.load_workbook(
                stream,
                read_only=True,
                data_only=True,
                keep_links=False,
            )
        except Exception as exc:
            raise FormatParseError(f"Unable to open XLSX workbook: {type(exc).__name__}") from exc

        try:
            if not wb.sheetnames:
                raise FormatParseError("XLSX workbook contains no worksheets.")
            ws = wb[wb.sheetnames[0]]
            for row_idx, raw_row in enumerate(ws.iter_rows(values_only=True), start=1):
                if cancel_check is not None and row_idx % 500 == 0 and cancel_check():
                    raise ParseCancelledError("XLSX parsing cancelled.")
                if row_idx > limits.max_rows:
                    raise FormatParseError(
                        f"XLSX row count exceeds maximum allowed limit ({limits.max_rows})."
                    )
                if len(raw_row) > limits.max_columns:
                    raise FormatParseError(
                        f"XLSX column count ({len(raw_row)}) exceeds limit ({limits.max_columns})."
                    )
                cleaned = tuple(_cell_to_str(cell) for cell in raw_row)
                yield TabularRow(row_number=row_idx, cells=cleaned)
        finally:
            wb.close()
