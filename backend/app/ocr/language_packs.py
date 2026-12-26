"""Language-pack inspection and offline Tesseract executable resolution."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytesseract

from app.config import AppSettings
from app.ocr.contracts import (
    OcrCapabilitySnapshot,
    OcrDependencyError,
    OcrLanguageStatus,
)

SUPPORTED_LANGUAGE_CHOICES: tuple[tuple[str, str], ...] = (
    ("eng", "English (eng)"),
    ("tam", "Tamil / தமிழ் (tam)"),
    ("eng+tam", "English + Tamil Mixed / ஆங்கிலம் + தமிழ் (eng+tam)"),
    ("tam+eng", "Tamil + English Mixed / தமிழ் + ஆங்கிலம் (tam+eng)"),
)

_WINDOWS_TESSERACT_CANDIDATES = (
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
)

INSTALL_GUIDANCE = (
    "Install Tesseract OCR offline and copy required .traineddata files "
    "(eng.traineddata, tam.traineddata) into the Tesseract tessdata directory, "
    "or configure CYBERINVEST_OCR_TESSERACT_CMD and CYBERINVEST_OCR_TESSDATA_DIR."
)


def resolve_tesseract_cmd(settings: AppSettings) -> str | None:
    """Locate local Tesseract executable without network calls."""
    if settings.ocr_tesseract_cmd:
        candidate = Path(settings.ocr_tesseract_cmd)
        if candidate.is_file():
            return str(candidate)
        return None
    which_hit = shutil.which("tesseract")
    if which_hit and Path(which_hit).is_file():
        return which_hit
    for path in _WINDOWS_TESSERACT_CANDIDATES:
        if path.is_file():
            return str(path)
    return None


def inspect_tesseract_capabilities(settings: AppSettings) -> OcrCapabilitySnapshot:
    """Probe local Tesseract binary, version, and installed tessdata language packs."""
    cmd_path = resolve_tesseract_cmd(settings)
    if not cmd_path:
        langs = tuple(
            OcrLanguageStatus(
                code=code,
                display_name=label,
                available=False,
                missing_packs=tuple(code.split("+")),
                detail="Tesseract OCR executable was not found on this system.",
            )
            for code, label in SUPPORTED_LANGUAGE_CHOICES
        )
        return OcrCapabilitySnapshot(
            engine_name="tesseract",
            engine_available=False,
            engine_version=None,
            license_name="Apache-2.0",
            installed_packs=(),
            languages=langs,
            low_confidence_threshold=settings.ocr_low_confidence_threshold,
            install_guidance=INSTALL_GUIDANCE,
        )

    pytesseract.pytesseract.tesseract_cmd = cmd_path
    tess_config = ""
    if settings.ocr_tessdata_dir:
        tess_dir = Path(settings.ocr_tessdata_dir)
        tess_config = f'--tessdata-dir "{tess_dir}"'

    try:
        version = str(pytesseract.get_tesseract_version())
        installed = tuple(sorted(set(pytesseract.get_languages(config=tess_config))))
    except Exception:
        langs = tuple(
            OcrLanguageStatus(
                code=code,
                display_name=label,
                available=False,
                missing_packs=tuple(code.split("+")),
                detail="Unable to query installed Tesseract language packs cleanly.",
            )
            for code, label in SUPPORTED_LANGUAGE_CHOICES
        )
        return OcrCapabilitySnapshot(
            engine_name="tesseract",
            engine_available=False,
            engine_version=None,
            license_name="Apache-2.0",
            installed_packs=(),
            languages=langs,
            low_confidence_threshold=settings.ocr_low_confidence_threshold,
            install_guidance=INSTALL_GUIDANCE,
        )

    installed_set = set(installed)
    lang_statuses: list[OcrLanguageStatus] = []
    any_missing = False
    for code, label in SUPPORTED_LANGUAGE_CHOICES:
        parts = [p.strip() for p in code.split("+") if p.strip()]
        missing = tuple(p for p in parts if p not in installed_set)
        if missing:
            any_missing = True
            detail = (
                f"Missing language pack(s): {', '.join(missing)}. "
                f"Place {', '.join(p + '.traineddata' for p in missing)} in tessdata."
            )
            lang_statuses.append(
                OcrLanguageStatus(
                    code=code,
                    display_name=label,
                    available=False,
                    missing_packs=missing,
                    detail=detail,
                )
            )
        else:
            lang_statuses.append(
                OcrLanguageStatus(
                    code=code,
                    display_name=label,
                    available=True,
                    missing_packs=(),
                    detail=f"Ready ({', '.join(parts)} installed offline).",
                )
            )

    return OcrCapabilitySnapshot(
        engine_name="tesseract",
        engine_available=True,
        engine_version=version,
        license_name="Apache-2.0",
        installed_packs=installed,
        languages=tuple(lang_statuses),
        low_confidence_threshold=settings.ocr_low_confidence_threshold,
        install_guidance=INSTALL_GUIDANCE if any_missing else None,
    )


def require_language_available(
    snapshot: OcrCapabilitySnapshot, language_spec: str
) -> OcrLanguageStatus:
    """Verify requested language pack is installed; never silently substitute."""
    if not snapshot.engine_available:
        raise OcrDependencyError(
            "Local OCR engine (Tesseract) is not available. " + INSTALL_GUIDANCE
        )
    allowed_codes = {code for code, _ in SUPPORTED_LANGUAGE_CHOICES}
    if language_spec not in allowed_codes:
        raise OcrDependencyError(
            f"Unsupported OCR language configuration '{language_spec}'. "
            f"Allowed: {', '.join(sorted(allowed_codes))}."
        )
    match = next((item for item in snapshot.languages if item.code == language_spec), None)
    if match is None or not match.available:
        missing_str = ", ".join(match.missing_packs) if match else language_spec
        raise OcrDependencyError(
            f"Requested OCR language '{language_spec}' is unavailable because "
            f"language pack(s) [{missing_str}] are missing. {INSTALL_GUIDANCE}"
        )
    return match
