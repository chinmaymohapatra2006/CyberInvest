"""Pre-parse format safety checks (ZIP bombs, dimension limits, OCR-required gates).

Purpose:
    Inspects untrusted files before invoking parsers to block ZIP bombs,
    oversized files, and unsupported or OCR-required formats cleanly.
"""

from __future__ import annotations

import zipfile
from typing import BinaryIO

from app.parsing.contracts import FormatParseError, FormatRequiresOcrError, ParserLimits
from app.schemas.evidence import EvidenceCategory, SignatureStatus


def validate_format_before_parse(
    stream: BinaryIO,
    *,
    category: EvidenceCategory,
    signature_status: SignatureStatus,
    file_size_bytes: int,
    max_file_size_bytes: int,
    limits: ParserLimits,
) -> None:
    """Validate format safety bounds before opening with parser libraries."""
    if file_size_bytes > max_file_size_bytes:
        raise FormatParseError(
            f"File size ({file_size_bytes} bytes) exceeds maximum limit ({max_file_size_bytes})."
        )
    if file_size_bytes == 0:
        raise FormatParseError("File is empty (0 bytes) and contains no extractable records.")

    if category == EvidenceCategory.IMAGE:
        raise FormatRequiresOcrError(
            "Image files require OCR for text extraction; OCR is not enabled in this phase."
        )

    if category == EvidenceCategory.UNSUPPORTED:
        raise FormatParseError(
            "Unsupported or mismatched file format cannot be parsed."
        )

    if signature_status == SignatureStatus.MISMATCH and category not in {
        EvidenceCategory.CSV,
        EvidenceCategory.TEXT,
    }:
        raise FormatParseError(
            "File signature does not match expected format; processing blocked for safety."
        )

    if category == EvidenceCategory.XLSX:
        _check_xlsx_zip_bomb(stream, limits)


def _check_xlsx_zip_bomb(stream: BinaryIO, limits: ParserLimits) -> None:
    """Inspect ZIP central directory uncompressed totals without extracting."""
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream, mode="r") as zf:
            total_uncompressed = 0
            total_compressed = 0
            entries = zf.infolist()
            if len(entries) > 5000:
                raise FormatParseError("XLSX archive contains excessive internal entries.")
            for info in entries:
                if ".." in info.filename or info.filename.startswith(("/", "\\")):
                    raise FormatParseError("XLSX archive contains unsafe zip-slip member path.")
                total_uncompressed += max(0, info.file_size)
                total_compressed += max(1, info.compress_size)
            if total_uncompressed > limits.max_xlsx_uncompressed_bytes:
                raise FormatParseError(
                    "XLSX uncompressed size exceeds safety threshold (potential ZIP bomb)."
                )
            ratio = total_uncompressed / max(total_compressed, 1)
            if total_uncompressed > 1_048_576 and ratio > limits.max_xlsx_compression_ratio:
                raise FormatParseError(
                    f"XLSX compression ratio ({ratio:.1f}x) exceeds safety limit."
                )
    except zipfile.BadZipFile as exc:
        raise FormatParseError("Corrupt XLSX archive.") from exc
    finally:
        stream.seek(0)
