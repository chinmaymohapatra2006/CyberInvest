"""Local Offline OCR subsystem public exports."""

from app.ocr.contracts import (
    OCR_OUTPUT_LABEL,
    OcrCancelledError,
    OcrCapabilitySnapshot,
    OcrDependencyError,
    OcrEngineProtocol,
    OcrExecutionError,
    OcrLanguageStatus,
    OcrPageExtraction,
    OcrUnsupportedFormatError,
    PreprocessingOptions,
)
from app.ocr.language_packs import inspect_tesseract_capabilities, require_language_available
from app.ocr.preprocessing import preprocess_working_image
from app.ocr.repository import OcrRepository
from app.ocr.service import OcrJobManager
from app.ocr.tesseract_adapter import TesseractOcrEngine
from app.ocr.workspace import OcrTempWorkspace

__all__ = [
    "OCR_OUTPUT_LABEL",
    "OcrCancelledError",
    "OcrCapabilitySnapshot",
    "OcrDependencyError",
    "OcrEngineProtocol",
    "OcrExecutionError",
    "OcrJobManager",
    "OcrLanguageStatus",
    "OcrPageExtraction",
    "OcrRepository",
    "OcrTempWorkspace",
    "OcrUnsupportedFormatError",
    "PreprocessingOptions",
    "TesseractOcrEngine",
    "inspect_tesseract_capabilities",
    "preprocess_working_image",
    "require_language_available",
]
