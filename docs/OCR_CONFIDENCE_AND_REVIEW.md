# OCR Confidence Handling, Provenance & IO Review (`OCR_CONFIDENCE_AND_REVIEW.md`)

## Output Labeling & Provenance
Every OCR result stored in `ocr_page_results` and served via `/api/v1/cases/{case_id}/ocr/pages` or `/verified-extracts` is permanently labeled:

```
PROCESSED EXTRACT (OCR)
```

Each page record retains:
- `case_id`, `job_id`, `evidence_file_id`
- `source_filename`, `source_relative_path`, `source_sha256`
- `page_number` (1-based original PDF page or image index `1`)
- `ocr_engine_name`, `ocr_engine_version`, `language_config`, `preprocessing_applied`
- `confidence_score` (`0.0`–`100.0` arithmetic mean over recognized Tesseract word confidences) and `processed_at`

## Confidence Threshold & Low-Confidence Gate
- Default threshold: `ocr_low_confidence_threshold = 65.0` (configurable).
- Pages with `confidence_score is None` or `confidence_score < threshold` automatically set `is_low_confidence = True` and `review_status = "PENDING_REVIEW"`, emitting an `OCR_LOW_CONFIDENCE_DETECTED` audit event.
- **Important**: OCR confidence scores reflect Tesseract's internal character/word statistical heuristic—they **do NOT** prove factual or evidentiary accuracy.

## Immutable IO Review Versioning & Prompt 6 Integration
- **Preservation**: IO review (`ACCEPTED`, `REJECTED`, or `CORRECTED` via `POST /ocr/pages/{page_id}/review`) never overwrites `ocr_page_results.extracted_text` or `confidence_score`. Every decision appends an immutable version (`version_number = 1, 2, ...`) in `ocr_reviewed_versions`.
- **Downstream Safeguard (`GET /api/v1/cases/{case_id}/ocr/verified-extracts`)**:
  - Unreviewed low-confidence pages (`is_low_confidence=True` and `review_status != "ACCEPTED"`) and rejected pages are **excluded** cleanly.
  - Uncertain OCR text is **never** automatically converted into structured `CDR`, `IPDR`, `CAF`, or `BANK` database records; Prompt 6 structured parsers remain isolated.
