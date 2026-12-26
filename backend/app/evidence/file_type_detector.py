"""Safe magic-byte & container file type identification (no content parsing or OCR).

Purpose:
    Identifies CSV, XLSX, XLS, PDF, IMAGE, TEXT, and UNSUPPORTED files using
    bounded header reads and ZIP central-directory checks without executing macros,
    extracting archives, parsing spreadsheets, or running OCR.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.schemas.evidence import EvidenceCategory, SignatureStatus

SAMPLE_READ_BYTES = 16384
PDF_SCAN_TAIL_BYTES = 65536

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp"})
TEXT_EXTENSIONS = frozenset({".txt", ".log", ".json", ".xml"})


@dataclass(frozen=True)
class FileTypeDetectionResult:
    """Outcome of safe signature + extension inspection."""

    extension: str
    detected_category: EvidenceCategory
    signature_status: SignatureStatus
    pdf_text_capability: str | None
    warning_detail: str | None


def _looks_like_text(sample: bytes) -> bool:
    if not sample:
        return True
    if b"\x00" in sample:
        return False
    try:
        decoded = sample.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        try:
            decoded = sample.decode("latin-1")
        except UnicodeDecodeError:
            return False
    printable = sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t")
    return (printable / max(len(decoded), 1)) >= 0.90


def _detect_magic_category(header: bytes) -> EvidenceCategory | None:
    if header.startswith(b"%PDF-"):
        return EvidenceCategory.PDF
    if (
        header.startswith(b"\x89PNG\r\n\x1a\n")
        or header.startswith(b"\xff\xd8\xff")
        or header.startswith((b"GIF87a", b"GIF89a"))
        or header.startswith(b"BM")
        or header.startswith((b"II*\x00", b"MM\x00*"))
        or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
    ):
        return EvidenceCategory.IMAGE
    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return EvidenceCategory.XLS
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return EvidenceCategory.XLSX  # further verified against central directory below
    return None


def _inspect_xlsx_container(stream: BinaryIO) -> tuple[bool, str | None]:
    """Check ZIP central directory entries only without extracting or parsing XML."""
    try:
        stream.seek(0)
        with zipfile.ZipFile(stream, mode="r") as zf:
            names = set(zf.namelist())
        if "[Content_Types].xml" in names and any(n.startswith("xl/") for n in names):
            return True, None
        return False, "ZIP container does not appear to be an OOXML Excel workbook."
    except zipfile.BadZipFile:
        return False, "File has ZIP header or .xlsx extension but is corrupt/invalid."
    except Exception:
        return False, "Unable to inspect OOXML container structure safely."


def _inspect_pdf_capability(stream: BinaryIO, file_size: int) -> tuple[bool, str, str | None]:
    """Inspect structural PDF markers safely without extracting text or running OCR."""
    try:
        stream.seek(0)
        head = stream.read(min(file_size, PDF_SCAN_TAIL_BYTES))
        tail = b""
        if file_size > PDF_SCAN_TAIL_BYTES:
            stream.seek(max(0, file_size - PDF_SCAN_TAIL_BYTES))
            tail = stream.read(PDF_SCAN_TAIL_BYTES)
        combined = head + tail
        if b"%%EOF" not in combined and b"/Root" not in combined and b"/Catalog" not in combined:
            return False, "UNKNOWN", "PDF structure appears incomplete or corrupt."
        has_font = b"/Font" in combined or b"/ToUnicode" in combined
        has_image = b"/Subtype /Image" in combined or b"/Subtype/Image" in combined
        if has_font:
            return True, "LIKELY_TEXT_BASED", None
        if has_image and not has_font:
            return (
                True,
                "LIKELY_SCANNED_OR_IMAGE",
                (
                    "PDF appears image-heavy without visible font dictionaries; "
                    "OCR may be required later."
                ),
            )
        return True, "UNKNOWN", None
    except Exception:
        return False, "UNKNOWN", "Unable to inspect PDF container markers safely."


def detect_file_type(
    stream: BinaryIO, *, filename: str, file_size: int
) -> FileTypeDetectionResult:
    """Identify evidence file category and extension/signature consistency safely."""
    ext = Path(filename).suffix.lower()[:32]
    stream.seek(0)
    sample = stream.read(SAMPLE_READ_BYTES)

    if file_size == 0:
        cat_by_ext = _category_from_extension(ext)
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=cat_by_ext,
            signature_status=SignatureStatus.UNKNOWN,
            pdf_text_capability=None,
            warning_detail="File is empty (0 bytes).",
        )

    magic_cat = _detect_magic_category(sample)

    if magic_cat == EvidenceCategory.PDF:
        valid_pdf, pdf_cap, pdf_warn = _inspect_pdf_capability(stream, file_size)
        if ext != ".pdf":
            return FileTypeDetectionResult(
                extension=ext,
                detected_category=EvidenceCategory.PDF,
                signature_status=SignatureStatus.MISMATCH,
                pdf_text_capability=pdf_cap,
                warning_detail=f"Signature is PDF but file extension is '{ext or '(none)'}'.",
            )
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.PDF,
            signature_status=SignatureStatus.MATCH if valid_pdf else SignatureStatus.MISMATCH,
            pdf_text_capability=pdf_cap,
            warning_detail=pdf_warn,
        )

    if magic_cat == EvidenceCategory.XLSX:
        is_xlsx, xlsx_warn = _inspect_xlsx_container(stream)
        if is_xlsx:
            sig_status = SignatureStatus.MATCH if ext == ".xlsx" else SignatureStatus.MISMATCH
            warn = (
                None
                if ext == ".xlsx"
                else f"Signature is OOXML XLSX but extension is '{ext or '(none)'}'."
            )
            return FileTypeDetectionResult(
                extension=ext,
                detected_category=EvidenceCategory.XLSX,
                signature_status=sig_status,
                pdf_text_capability=None,
                warning_detail=warn,
            )
        sig_err = (
            SignatureStatus.MISMATCH if ext == ".xlsx" else SignatureStatus.UNKNOWN
        )
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.UNSUPPORTED,
            signature_status=sig_err,
            pdf_text_capability=None,
            warning_detail=xlsx_warn,
        )

    if magic_cat == EvidenceCategory.XLS:
        sig_status = SignatureStatus.MATCH if ext == ".xls" else SignatureStatus.MISMATCH
        warn = (
            None
            if ext == ".xls"
            else f"Signature is OLE2 XLS/compound document but extension is '{ext or '(none)'}'."
        )
        xls_cat = (
            EvidenceCategory.XLS if ext == ".xls" else EvidenceCategory.UNSUPPORTED
        )
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=xls_cat,
            signature_status=sig_status,
            pdf_text_capability=None,
            warning_detail=warn,
        )

    if magic_cat == EvidenceCategory.IMAGE:
        sig_status = (
            SignatureStatus.MATCH if ext in IMAGE_EXTENSIONS else SignatureStatus.MISMATCH
        )
        warn = (
            None
            if sig_status == SignatureStatus.MATCH
            else f"Signature is image format but extension is '{ext or '(none)'}'."
        )
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.IMAGE,
            signature_status=sig_status,
            pdf_text_capability=None,
            warning_detail=warn,
        )

    # No binary container magic matched; evaluate text/CSV vs unsupported/corrupt binary.
    is_text = _looks_like_text(sample)
    if ext == ".csv":
        if is_text:
            return FileTypeDetectionResult(
                extension=ext,
                detected_category=EvidenceCategory.CSV,
                signature_status=SignatureStatus.MATCH,
                pdf_text_capability=None,
                warning_detail=None,
            )
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.UNSUPPORTED,
            signature_status=SignatureStatus.MISMATCH,
            pdf_text_capability=None,
            warning_detail="File has .csv extension but contains non-text/binary bytes.",
        )

    if ext in TEXT_EXTENSIONS:
        if is_text:
            return FileTypeDetectionResult(
                extension=ext,
                detected_category=EvidenceCategory.TEXT,
                signature_status=SignatureStatus.MATCH,
                pdf_text_capability=None,
                warning_detail=None,
            )
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.UNSUPPORTED,
            signature_status=SignatureStatus.MISMATCH,
            pdf_text_capability=None,
            warning_detail=f"File has '{ext}' extension but contains binary bytes.",
        )

    if ext in {".pdf", ".xlsx", ".xls", *IMAGE_EXTENSIONS}:
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.UNSUPPORTED,
            signature_status=SignatureStatus.MISMATCH,
            pdf_text_capability=None,
            warning_detail=f"File content does not match expected '{ext}' file signature.",
        )

    if is_text and ext in {"", ".log", ".md", ".tsv"}:
        return FileTypeDetectionResult(
            extension=ext,
            detected_category=EvidenceCategory.TEXT,
            signature_status=SignatureStatus.UNKNOWN,
            pdf_text_capability=None,
            warning_detail=None,
        )

    return FileTypeDetectionResult(
        extension=ext,
        detected_category=EvidenceCategory.UNSUPPORTED,
        signature_status=SignatureStatus.UNKNOWN,
        pdf_text_capability=None,
        warning_detail=f"Unsupported file format '{ext or '(no extension)'}'.",
    )


def _category_from_extension(ext: str) -> EvidenceCategory:
    if ext == ".csv":
        return EvidenceCategory.CSV
    if ext == ".xlsx":
        return EvidenceCategory.XLSX
    if ext == ".xls":
        return EvidenceCategory.XLS
    if ext == ".pdf":
        return EvidenceCategory.PDF
    if ext in IMAGE_EXTENSIONS:
        return EvidenceCategory.IMAGE
    if ext in TEXT_EXTENSIONS:
        return EvidenceCategory.TEXT
    return EvidenceCategory.UNSUPPORTED
