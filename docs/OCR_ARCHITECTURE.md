# Local Offline OCR Architecture (Prompt 7)

## Overview
CyberInvest AI Prompt 7 provides a fully local, CPU-compatible offline OCR subsystem under `backend/app/ocr/` and `frontend/src/features/ocr/CaseOcrPage.tsx`. No external OCR APIs, cloud services, automatic downloads, or AI language models are used.

## Selected Engine & Licensing
- **Primary Engine**: Tesseract OCR (`tesseract.exe` + `pytesseract` Python wrapper).
  - Observed local host version during verification: **`5.5.3.20260724`** (`pytesseract 0.3.13`).
  - **Licenses**:
    - Tesseract OCR & `pytesseract`: Apache-2.0
    - `Pillow`: HPND (MIT-style permissive license)
    - `PyMuPDF` (`fitz`, used strictly for page-by-page rasterization of PDF containers): AGPL-3.0 (commercial licensing option applies for proprietary closed-source redistribution).

## Module Boundaries

| Module | Path | Responsibility |
| --- | --- | --- |
| Contracts | `backend/app/ocr/contracts.py` | Provider-neutral `OcrEngineProtocol`, `PreprocessingOptions`, `OcrPageExtraction`, `OCR_OUTPUT_LABEL` (`"PROCESSED EXTRACT (OCR)"`), and typed exceptions. |
| Language Packs | `backend/app/ocr/language_packs.py` | Resolves local `tesseract.exe` & `tessdata`, probes `eng`/`tam` pack availability without silent fallback, and returns explicit install guidance. |
| Workspace | `backend/app/ocr/workspace.py` | Creates and deterministically cleans up isolated temporary directories (`0o700`) for working images. |
| Preprocessing | `backend/app/ocr/preprocessing.py` | Applies optional safe transformations (`grayscale`, `auto_contrast`, `median_denoise`, `threshold_binarize`, orthogonal rotation) exclusively on working copies. |
| Renderer | `backend/app/ocr/renderer.py` | Single-page PDF streaming via PyMuPDF and safe image loading (`.jpg`, `.jpeg`, `.png`, `.tif`, `.tiff`) with pixel/page limits and bomb detection. |
| Tesseract Adapter | `backend/app/ocr/tesseract_adapter.py` | Implements `OcrEngineProtocol` via `pytesseract.image_to_data` with per-page timeout and mean word confidence scoring. |
| Repository | `backend/app/ocr/repository.py` | Case-scoped queries for jobs, page results, reviewed versions, warnings, and Prompt 6 `list_verified_extracts`. |
| Orchestrator | `backend/app/ocr/service.py` | `OcrJobManager`: RBAC, case isolation, `NEEDS_OCR` candidate detection, explicit confirmation & selection checks, SHA-256 verification, page-level execution, retry, cancel, restart recovery, and audit logging. |
| ORM & Migration | `backend/app/database/ocr_models.py`, `backend/alembic/versions/0006_local_ocr.py` | Stores `ocr_engine_configs`, `ocr_language_configs`, `ocr_jobs`, `ocr_page_results`, `ocr_reviewed_versions`, and `ocr_processing_warnings`. |
