"""Read-only XLS (OLE2 legacy Excel) format reader."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import BinaryIO

import xlrd

from app.parsing.contracts import (
    FormatParseError,
    ParseCancelledError,
    ParserLimits,
    TabularRow,
)


class XlsFormatReader:
    """Reads legacy .xls workbooks safely via xlrd without executing macros."""

    name = "xls_reader"
    version = "1.0.0"

    def iter_rows(
        self,
        stream: BinaryIO,
        *,
        limits: ParserLimits,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Iterator[TabularRow]:
        stream.seek(0)
        raw_bytes = stream.read()
        try:
            wb = xlrd.open_workbook(file_contents=raw_bytes, on_demand=True)
        except Exception as exc:
            raise FormatParseError(f"Unable to open XLS workbook: {type(exc).__name__}") from exc

        try:
            if wb.nsheets < 1:
                raise FormatParseError("XLS workbook contains no sheets.")
            sheet = wb.sheet_by_index(0)
            if sheet.ncols > limits.max_columns:
                raise FormatParseError(
                    f"XLS column count ({sheet.ncols}) exceeds limit ({limits.max_columns})."
                )
            if sheet.nrows > limits.max_rows:
                raise FormatParseError(
                    f"XLS row count ({sheet.nrows}) exceeds limit ({limits.max_rows})."
                )
            for r_idx in range(sheet.nrows):
                if cancel_check is not None and r_idx % 500 == 0 and cancel_check():
                    raise ParseCancelledError("XLS parsing cancelled.")
                row_vals: list[str] = []
                for c_idx in range(sheet.ncols):
                    cell = sheet.cell(r_idx, c_idx)
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        dt_tuple = xlrd.xldate_as_tuple(cell.value, wb.datemode)
                        row_vals.append(
                            f"{dt_tuple[0]:04d}-{dt_tuple[1]:02d}-{dt_tuple[2]:02d} "
                            f"{dt_tuple[3]:02d}:{dt_tuple[4]:02d}:{dt_tuple[5]:02d}"
                        )
                    elif cell.ctype == xlrd.XL_CELL_NUMBER and float(cell.value).is_integer():
                        row_vals.append(str(int(cell.value)))
                    else:
                        row_vals.append(str(cell.value).replace("\x00", "").strip())
                yield TabularRow(row_number=r_idx + 1, cells=tuple(row_vals))
        finally:
            wb.release_resources()
