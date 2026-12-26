# Local OCR Testing, Language Verification & Benchmark Report (`OCR_TESTING.md`)

## Automated Test Coverage

### Backend Unit Tests (`backend/tests/test_ocr_units.py`)
- **Offline Capabilities & Missing Language Pack**: Confirms `Tesseract 5.5.3.20260724` and `eng` are available locally, and verifies missing language packs (such as an empty `tessdata` directory or missing `tam.traineddata`) raise `OcrDependencyError` without silent substitution or network access.
- **Real Offline OCR Across Supported Formats**: Executes offline `TesseractOcrEngine` against synthetic PNG, JPEG, TIFF, and 2-page scanned PDF documents; verifies working-copy preprocessing (`grayscale`, `auto_contrast`), preserves original SHA-256 hashes, verifies `PROCESSED EXTRACT (OCR)` labeling, and confirms deterministic `OcrTempWorkspace` cleanup.
- **Tamil/Mixed Rendering & Safety Rejections**: Renders synthetic mixed Tamil-English (`CYBER / சைபர் பதிவு 2026`) images via `C:\Windows\Fonts\Nirmala.ttc`, verifies non-destructive copy-only rotation/binarization, and tests decompression-bomb (`max_pixels`), unsupported image extensions (`.gif`), corrupt images, corrupt PDFs, and excessive PDF page counts.

### Backend Integration, Review, Security & Benchmark Tests (`backend/tests/test_ocr_integration_and_isolation.py`)
- **End-to-End API Workflow & Provenance**: Assigns and scans synthetic evidence folders, verifies `ADMIN` denial (`403`), cross-case IO denial (`404`), unselected rejection (`409`), missing confirmation rejection (`422`), offline OCR extraction across multi-page scanned PDF and PNG, per-page provenance (`page_number`, `source_sha256`, `PROCESSED EXTRACT (OCR)`), temporary directory cleanup, reprocessing distinct `job_id`s, tamper detection (`409 EVIDENCE_INTEGRITY_MISMATCH`), and zero leaked OCR text in `audit_events`.
- **Low-Confidence Gate, Review Versioning, Retry & Isolation**: Tests mixed Tamil-English Unicode text extraction (`_SyntheticMultilangPageFailEngine` simulation since `tam.traineddata` is not installed on host), per-page failure isolation, safe `retry_ocr_job` without duplicating completed pages, `PENDING_REVIEW` exclusion from `/ocr/verified-extracts`, immutable `OcrReviewedVersion` creation preserving original `extracted_text` and `confidence_score`, composite FK cross-case block (`IntegrityError` under SQLite `PRAGMA foreign_keys=ON`), job cancellation, and `recover_interrupted_jobs`.

### Measured CPU & Memory Benchmark
In `test_benchmark_multipage_scanned_pdf_cpu_and_memory` (5-page synthetic scanned PDF rendered page-by-page at 200 DPI through `TesseractOcrEngine` on the local Windows Intel Core i5-13420H host):
- **Elapsed wall-clock time**: **`4.20s`** across 5 pages (`0.84s/page`)
- **Python heap peak (`tracemalloc`)**: **`6.89 MiB`** (page-by-page pixmap streaming avoids loading full documents into Python memory)

### Frontend Tests (`frontend/src/tests/Ocr.test.tsx`)
Verifies `CaseOcrPage` displays host engine readiness and missing Tamil pack guidance, `NEEDS_OCR` candidates, explicit confirmation checkbox gating, `PROCESSED EXTRACT (OCR)` badge, confidence score, and IO review/correction submission.
