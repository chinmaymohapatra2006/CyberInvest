"""Tesseract offline OCR adapter implementing OcrEngineProtocol."""

from __future__ import annotations

import time
from pathlib import Path

import pytesseract
from PIL import Image
from pytesseract import Output

from app.config import AppSettings
from app.ocr.contracts import (
    OCR_OUTPUT_LABEL,
    OcrCapabilitySnapshot,
    OcrExecutionError,
    OcrPageExtraction,
)
from app.ocr.language_packs import inspect_tesseract_capabilities, require_language_available


class TesseractOcrEngine:
    """Offline CPU Tesseract OCR engine with per-page timeout and word-confidence scoring."""

    engine_name = "tesseract"
    license_name = "Apache-2.0"

    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings

    def probe_capabilities(self, *, low_confidence_threshold: float) -> OcrCapabilitySnapshot:
        snap = inspect_tesseract_capabilities(self._settings)
        return OcrCapabilitySnapshot(
            engine_name=snap.engine_name,
            engine_available=snap.engine_available,
            engine_version=snap.engine_version,
            license_name=snap.license_name,
            installed_packs=snap.installed_packs,
            languages=snap.languages,
            low_confidence_threshold=low_confidence_threshold,
            install_guidance=snap.install_guidance,
        )

    def validate_language_pack(self, language_spec: str) -> None:
        snap = inspect_tesseract_capabilities(self._settings)
        require_language_available(snap, language_spec)

    def extract_page(
        self,
        image: Image.Image | Path,
        *,
        language_spec: str,
        timeout_seconds: int,
    ) -> OcrPageExtraction:
        snap = inspect_tesseract_capabilities(self._settings)
        require_language_available(snap, language_spec)

        tess_config = ""
        if self._settings.ocr_tessdata_dir:
            tess_config = f'--tessdata-dir "{self._settings.ocr_tessdata_dir}"'

        started = time.perf_counter()
        target_input: Image.Image | str = str(image) if isinstance(image, Path) else image
        try:
            data = pytesseract.image_to_data(
                target_input,
                lang=language_spec,
                config=tess_config,
                output_type=Output.DICT,
                timeout=max(1, timeout_seconds),
            )
        except RuntimeError as exc:
            raise OcrExecutionError(f"OCR page timed out or exited abnormally: {exc}") from exc
        except pytesseract.TesseractError as exc:
            raise OcrExecutionError(f"Tesseract OCR error: {exc}") from exc

        duration_ms = max(0, int((time.perf_counter() - started) * 1000))
        text_out, confidence = _reconstruct_text_and_confidence(data)
        warnings: list[str] = []
        if not text_out.strip():
            warnings.append("No text tokens were recognized on this page.")

        return OcrPageExtraction(
            extracted_text=text_out,
            confidence_score=confidence,
            duration_ms=duration_ms,
            engine_name=self.engine_name,
            engine_version=snap.engine_version or "unknown",
            language_config=language_spec,
            output_label=OCR_OUTPUT_LABEL,
            warnings=tuple(warnings),
        )


def _reconstruct_text_and_confidence(data: dict[str, list]) -> tuple[str, float | None]:
    """Build reading-order lines and mean word confidence (0..100) from Tesseract TSV dict."""
    texts = data.get("text", [])
    confs = data.get("conf", [])
    block_nums = data.get("block_num", [])
    par_nums = data.get("par_num", [])
    line_nums = data.get("line_num", [])

    line_buckets: dict[tuple[int, int, int], list[str]] = {}
    conf_values: list[float] = []

    total = len(texts)
    for idx in range(total):
        word = str(texts[idx] or "").replace("\x00", "").strip()
        raw_conf = confs[idx] if idx < len(confs) else -1
        try:
            conf_f = float(raw_conf)
        except (TypeError, ValueError):
            conf_f = -1.0

        if word:
            key = (
                int(block_nums[idx]) if idx < len(block_nums) else 0,
                int(par_nums[idx]) if idx < len(par_nums) else 0,
                int(line_nums[idx]) if idx < len(line_nums) else 0,
            )
            line_buckets.setdefault(key, []).append(word)
            if conf_f >= 0.0:
                conf_values.append(conf_f)

    reconstructed_lines = [" ".join(words) for words in line_buckets.values() if words]
    full_text = "\n".join(reconstructed_lines)
    avg_conf = round(sum(conf_values) / len(conf_values), 2) if conf_values else None
    return full_text, avg_conf
