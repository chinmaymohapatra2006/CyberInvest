"""Pure-Python text-based PDF reader (never runs OCR; flags scanned PDFs)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import BinaryIO

from pypdf import PdfReader

from app.parsing.contracts import (
    FormatParseError,
    FormatRequiresOcrError,
    ParseCancelledError,
    PdfPageText,
)

MAX_PDF_PAGES = 2000


class PdfTextFormatReader:
    """Extracts embedded text per page using pypdf; flags scanned PDFs for future OCR."""

    name = "pdf_text_reader"
    version = "1.0.0"

    def iter_pages(
        self,
        stream: BinaryIO,
        *,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Iterator[PdfPageText]:
        stream.seek(0)
        try:
            reader = PdfReader(stream, strict=False)
        except Exception as exc:
            raise FormatParseError(f"Unable to read PDF document: {type(exc).__name__}") from exc

        if reader.is_encrypted:
            raise FormatParseError("PDF document is encrypted and cannot be extracted.")

        page_count = len(reader.pages)
        if page_count == 0:
            raise FormatParseError("PDF document contains zero pages.")
        if page_count > MAX_PDF_PAGES:
            raise FormatParseError(
                f"PDF page count ({page_count}) exceeds limit ({MAX_PDF_PAGES})."
            )

        pages: list[PdfPageText] = []
        non_ws_chars = 0
        for idx, page in enumerate(reader.pages, start=1):
            if cancel_check is not None and cancel_check():
                raise ParseCancelledError("PDF extraction cancelled.")
            try:
                text = page.extract_text() or ""
            except Exception as exc:
                raise FormatParseError(
                    f"Failed extracting text from PDF page {idx}: {type(exc).__name__}"
                ) from exc
            cleaned = text.replace("\x00", "")
            non_ws_chars += len("".join(cleaned.split()))
            pages.append(PdfPageText(page_number=idx, text=cleaned))

        if non_ws_chars < 15:
            raise FormatRequiresOcrError(
                "PDF contains no extractable embedded text and requires OCR (not enabled yet)."
            )

        yield from pages
