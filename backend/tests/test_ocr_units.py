"""Unit tests for offline Tesseract OCR, Tamil/English language checks, safety & workspace."""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import fitz
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.config import AppEnvironment, AppSettings
from app.ocr.contracts import (
    OCR_OUTPUT_LABEL,
    OcrDependencyError,
    OcrExecutionError,
    OcrUnsupportedFormatError,
    PreprocessingOptions,
)
from app.ocr.language_packs import inspect_tesseract_capabilities, require_language_available
from app.ocr.preprocessing import preprocess_working_image
from app.ocr.renderer import inspect_pdf_page_count, iter_pdf_page_images, load_safe_image
from app.ocr.tesseract_adapter import TesseractOcrEngine
from app.ocr.workspace import OcrTempWorkspace
from app.schemas.evidence import EvidenceCategory, SignatureStatus


def _render_text_image_bytes(
    text_lines: list[str], *, fmt: str = "PNG", size: tuple[int, int] = (900, 240)
) -> bytes:
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    font_path = Path(r"C:\Windows\Fonts\Nirmala.ttc")
    if font_path.is_file():
        font = ImageFont.truetype(str(font_path), 36)
    else:
        font = ImageFont.load_default()
    y = 30
    for line in text_lines:
        draw.text((30, y), line, fill="black", font=font)
        y += 55
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _build_scanned_pdf(page_texts: list[list[str]], out_path: Path) -> None:
    doc = fitz.open()
    for lines in page_texts:
        png_bytes = _render_text_image_bytes(lines, fmt="PNG", size=(1000, 320))
        page = doc.new_page(width=600, height=250)
        page.insert_image(fitz.Rect(20, 20, 580, 220), stream=png_bytes)
    doc.save(str(out_path))
    doc.close()


def test_offline_tesseract_capabilities_and_missing_tamil_pack_rejected(tmp_path: Path) -> None:
    settings = AppSettings(env=AppEnvironment.TEST)
    snap = inspect_tesseract_capabilities(settings)
    assert snap.engine_available is True
    assert snap.engine_name == "tesseract"
    assert snap.engine_version is not None
    assert "eng" in snap.installed_packs

    eng_status = require_language_available(snap, "eng")
    assert eng_status.available is True

    # Point to an empty tessdata directory to prove missing-pack handling without silent fallback.
    empty_tess = tmp_path / "empty_tessdata"
    empty_tess.mkdir()
    missing_settings = AppSettings(env=AppEnvironment.TEST, ocr_tessdata_dir=str(empty_tess))
    missing_snap = inspect_tesseract_capabilities(missing_settings)
    with pytest.raises(OcrDependencyError, match="missing"):
        require_language_available(missing_snap, "tam")


def test_real_english_ocr_on_png_jpeg_tiff_and_multipage_pdf(tmp_path: Path) -> None:
    settings = AppSettings(env=AppEnvironment.TEST)
    engine = TesseractOcrEngine(settings)

    for ext, fmt in (("scan.png", "PNG"), ("scan.jpg", "JPEG"), ("scan.tiff", "TIFF")):
        raw = _render_text_image_bytes(["CYBER CASE 2026", "EVIDENCE EXTRACT VERIFY"], fmt=fmt)
        f_path = tmp_path / ext
        f_path.write_bytes(raw)
        orig_sha = hashlib.sha256(f_path.read_bytes()).hexdigest()

        with f_path.open("rb") as handle:
            loaded = load_safe_image(
                handle,
                filename=ext,
                category=EvidenceCategory.IMAGE,
                signature_status=SignatureStatus.MATCH,
                max_pixels=40_000_000,
            )
        working, ops = preprocess_working_image(
            loaded, PreprocessingOptions(grayscale=True, auto_contrast=True)
        )
        assert ops == ["grayscale", "auto_contrast"]
        with OcrTempWorkspace(base_dir=str(tmp_path / "tmp_ws")) as ws:
            p_path = ws.make_temp_image_path(1)
            working.save(p_path, format="PNG")
            result = engine.extract_page(p_path, language_spec="eng", timeout_seconds=30)
            p_path.unlink(missing_ok=True)
        assert not ws.root.exists()
        assert result.output_label == OCR_OUTPUT_LABEL
        assert "CYBER" in result.extracted_text.upper()
        assert result.confidence_score is not None and result.confidence_score > 40.0
        assert hashlib.sha256(f_path.read_bytes()).hexdigest() == orig_sha

    # Scanned multi-page PDF streamed page by page
    pdf_path = tmp_path / "scanned_multi.pdf"
    _build_scanned_pdf(
        [["PAGE ONE EVIDENCE 101"], ["PAGE TWO STATEMENT 202"]],
        pdf_path,
    )
    with pdf_path.open("rb") as pdf_stream:
        assert inspect_pdf_page_count(pdf_stream, max_pages=10) == 2
        pages = list(
            iter_pdf_page_images(pdf_stream, dpi=150, max_pages=10, max_pixels=40_000_000)
        )
    assert [p[0] for p in pages] == [1, 2]
    res1 = engine.extract_page(pages[0][1], language_spec="eng", timeout_seconds=30)  # type: ignore[arg-type]
    res2 = engine.extract_page(pages[1][1], language_spec="eng", timeout_seconds=30)  # type: ignore[arg-type]
    assert "101" in res1.extracted_text and "202" in res2.extracted_text


def test_tamil_mixed_rendering_and_safety_rejections(tmp_path: Path) -> None:
    # Verify Tamil + English synthetic image renders locally and preprocessing is copy-only.
    tamil_png = _render_text_image_bytes(["CYBER / சைபர் பதிவு 2026"])
    orig_img = Image.open(io.BytesIO(tamil_png))
    orig_size = orig_img.size
    rotated, applied = preprocess_working_image(
        orig_img,
        PreprocessingOptions(grayscale=True, denoise=True, binarize=True, rotate_degrees=90),
    )
    assert orig_img.size == orig_size
    assert rotated.size == (orig_size[1], orig_size[0])
    assert applied == ["rotate_90", "grayscale", "median_denoise", "threshold_binarize"]

    # Decompression bomb / oversized pixel guard
    big_img = Image.new("RGB", (500, 500), color="white")
    big_buf = io.BytesIO()
    big_img.save(big_buf, format="PNG")
    big_buf.seek(0)
    with pytest.raises(OcrExecutionError, match="pixel"):
        load_safe_image(
            big_buf,
            filename="huge.png",
            category=EvidenceCategory.IMAGE,
            signature_status=SignatureStatus.MATCH,
            max_pixels=10_000,
        )

    # Unsupported image extension rejected clearly
    with pytest.raises(OcrUnsupportedFormatError):
        load_safe_image(
            io.BytesIO(b"GIF89a"),
            filename="anim.gif",
            category=EvidenceCategory.IMAGE,
            signature_status=SignatureStatus.MATCH,
            max_pixels=1_000_000,
        )

    # Corrupt image rejected safely
    with pytest.raises(OcrExecutionError, match="Corrupt"):
        load_safe_image(
            io.BytesIO(b"\x89PNG\r\n\x1a\nbad-corrupt"),
            filename="bad.png",
            category=EvidenceCategory.IMAGE,
            signature_status=SignatureStatus.MATCH,
            max_pixels=1_000_000,
        )

    # Corrupt PDF & excessive PDF page count rejected safely
    with pytest.raises(OcrExecutionError, match="Corrupt|Unable"):
        inspect_pdf_page_count(io.BytesIO(b"%PDF-corrupt"), max_pages=10)

    multi_pdf = tmp_path / "three_pages.pdf"
    _build_scanned_pdf([["P1"], ["P2"], ["P3"]], multi_pdf)
    with multi_pdf.open("rb") as stream, pytest.raises(OcrExecutionError, match="exceeds"):
        inspect_pdf_page_count(stream, max_pages=2)
