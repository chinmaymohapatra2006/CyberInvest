"""Safe streaming PDF page rasterizer and bounded image loader."""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import BinaryIO

import fitz
from PIL import Image, ImageOps, UnidentifiedImageError

from app.ocr.contracts import (
    OcrCancelledError,
    OcrExecutionError,
    OcrUnsupportedFormatError,
)
from app.schemas.evidence import EvidenceCategory, SignatureStatus

SUPPORTED_IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff"})


def inspect_pdf_page_count(stream: BinaryIO, *, max_pages: int) -> int:
    """Inspect PDF page count without loading pages into memory."""
    stream.seek(0)
    data = stream.read()
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.is_encrypted:
                raise OcrExecutionError("PDF document is encrypted and cannot be processed.")
            count = int(doc.page_count)
    except OcrExecutionError:
        raise
    except Exception as exc:
        raise OcrExecutionError(
            f"Corrupt or unreadable PDF container: {type(exc).__name__}"
        ) from exc

    if count == 0:
        raise OcrExecutionError("PDF contains zero pages.")
    if count > max_pages:
        raise OcrExecutionError(
            f"PDF page count ({count}) exceeds configured OCR limit ({max_pages})."
        )
    return count


def iter_pdf_page_images(
    stream: BinaryIO,
    *,
    dpi: int,
    max_pages: int,
    max_pixels: int,
    cancel_check: Callable[[], bool] | None = None,
) -> Iterator[tuple[int, Image.Image | Exception]]:
    """Yield (1-based page_number, RGB PIL.Image or per-page Exception) one page at a time."""
    stream.seek(0)
    data = stream.read()
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise OcrExecutionError(
            f"Unable to open PDF for OCR rendering: {type(exc).__name__}"
        ) from exc

    try:
        if doc.is_encrypted:
            raise OcrExecutionError("PDF document is encrypted and cannot be processed.")
        total = int(doc.page_count)
        if total == 0:
            raise OcrExecutionError("PDF contains zero pages.")
        if total > max_pages:
            raise OcrExecutionError(
                f"PDF page count ({total}) exceeds configured OCR limit ({max_pages})."
            )

        zoom = max(72, dpi) / 72.0
        matrix = fitz.Matrix(zoom, zoom)
        for idx in range(total):
            page_no = idx + 1
            if cancel_check is not None and cancel_check():
                raise OcrCancelledError("OCR job cancelled during PDF page rendering.")
            pix = None
            try:
                page = doc.load_page(idx)
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                if pix.width * pix.height > max_pixels:
                    raise OcrExecutionError(
                        f"Rendered page {page_no} exceeds pixel safety limit ({max_pixels})."
                    )
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                yield page_no, img
            except OcrCancelledError:
                raise
            except Exception as exc:
                yield page_no, OcrExecutionError(f"Page {page_no} render error: {exc}")
            finally:
                if pix is not None:
                    pix = None
    finally:
        doc.close()


def load_safe_image(
    stream: BinaryIO,
    *,
    filename: str,
    category: EvidenceCategory,
    signature_status: SignatureStatus,
    max_pixels: int,
) -> Image.Image:
    """Validate extension, signature, and decompression-bomb limits on image evidence."""
    if category != EvidenceCategory.IMAGE:
        raise OcrUnsupportedFormatError(f"Expected IMAGE category, got {category.value}.")
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        raise OcrUnsupportedFormatError(
            f"Image format '{ext}' is unsupported for OCR. Allowed: JPEG, JPG, PNG, TIFF."
        )
    if signature_status == SignatureStatus.MISMATCH:
        raise OcrExecutionError("Image signature mismatch detected; processing blocked for safety.")

    prev_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = max_pixels
    stream.seek(0)
    raw_bytes = stream.read()
    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(raw_bytes)) as loaded:
            if loaded.width * loaded.height > max_pixels:
                raise OcrExecutionError(
                    f"Image dimensions ({loaded.width}x{loaded.height}) exceed "
                    f"pixel safety limit ({max_pixels})."
                )
            transposed = ImageOps.exif_transpose(loaded)
            return transposed.convert("RGB")
    except Image.DecompressionBombError as exc:
        raise OcrExecutionError(
            "Image rejected as potential decompression bomb (exceeds pixel limit)."
        ) from exc
    except OcrExecutionError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise OcrExecutionError(f"Corrupt or malformed image file: {type(exc).__name__}") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_limit
