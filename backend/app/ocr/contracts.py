"""Provider-neutral contracts and exceptions for the local offline OCR subsystem."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol

from PIL import Image

OCR_OUTPUT_LABEL = "PROCESSED EXTRACT (OCR)"

SupportedLanguageSpec = Literal["eng", "tam", "eng+tam", "tam+eng"]


class OcrDependencyError(RuntimeError):
    """Raised when the local OCR binary or a requested language pack is unavailable."""


class OcrExecutionError(RuntimeError):
    """Raised when an OCR page/document fails processing or exceeds safety limits."""


class OcrUnsupportedFormatError(RuntimeError):
    """Raised when a file extension or signature is not eligible for local OCR."""


class OcrCancelledError(RuntimeError):
    """Raised when cooperative cancellation stops OCR processing."""


@dataclass(frozen=True)
class PreprocessingOptions:
    """Explicit opt-in image preprocessing steps applied only to temporary working copies."""

    grayscale: bool = True
    auto_contrast: bool = False
    denoise: bool = False
    binarize: bool = False
    rotate_degrees: Literal[0, 90, 180, 270] = 0

    def active_labels(self) -> list[str]:
        ops: list[str] = []
        if self.rotate_degrees:
            ops.append(f"rotate_{self.rotate_degrees}")
        if self.grayscale:
            ops.append("grayscale")
        if self.auto_contrast:
            ops.append("auto_contrast")
        if self.denoise:
            ops.append("median_denoise")
        if self.binarize:
            ops.append("threshold_binarize")
        return ops


@dataclass(frozen=True)
class OcrLanguageStatus:
    """Availability record for a configured OCR language option."""

    code: str
    display_name: str
    available: bool
    missing_packs: tuple[str, ...]
    detail: str


@dataclass(frozen=True)
class OcrCapabilitySnapshot:
    """Observed host OCR readiness without assuming language packs exist."""

    engine_name: str
    engine_available: bool
    engine_version: str | None
    license_name: str
    installed_packs: tuple[str, ...]
    languages: tuple[OcrLanguageStatus, ...]
    low_confidence_threshold: float
    install_guidance: str | None


@dataclass(frozen=True)
class OcrPageExtraction:
    """Single-page OCR output returned by an offline OCR adapter."""

    extracted_text: str
    confidence_score: float | None
    duration_ms: int
    engine_name: str
    engine_version: str
    language_config: str
    output_label: str = OCR_OUTPUT_LABEL
    warnings: tuple[str, ...] = field(default_factory=tuple)


class OcrEngineProtocol(Protocol):
    """Provider-neutral offline OCR adapter interface."""

    engine_name: str
    license_name: str

    def probe_capabilities(self, *, low_confidence_threshold: float) -> OcrCapabilitySnapshot: ...

    def validate_language_pack(self, language_spec: str) -> None: ...

    def extract_page(
        self,
        image: Image.Image | Path,
        *,
        language_spec: str,
        timeout_seconds: int,
    ) -> OcrPageExtraction: ...
