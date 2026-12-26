# Evidence Citations & Response Contract (`EVIDENCE_CITATIONS.md`)

Every evidence-derived finding uses `EvidenceCitationService` (`backend/app/agent/citations.py`) and `AgentResponseContract` (`backend/app/agent/response_contract.py`):

- **Citation Fields**: `citation_id`, `case_number`, `evidence_filename`, `evidence_file_id`, `relative_path`, `row_number`, `page_number`, `processing_job_id`, `source_sha256`, `is_ocr`, `ocr_output_label`, `ocr_confidence_score`, `ocr_review_status`, `provenance_verified`, and `unsupported_reason`.
- **Anti-Fabrication Rule**: Citations missing `evidence_file_id`, `evidence_filename`, or 64-character `source_sha256` are flagged `provenance_verified = False` with an explicit `unsupported_reason`. Cross-case citations are stripped and reported as warnings.
- **OCR Labeling**: Citations originating from OCR always preserve `is_ocr = True`, `ocr_output_label = "PROCESSED EXTRACT (OCR)"`, `ocr_confidence_score`, and `ocr_review_status`; unaccepted OCR emits explicit warnings and is never shown as verified original text.
- **Response Separation**: `AgentResponseContract` separates `deterministic_data` from future model text (`is_deterministic_only` flag and `model_metadata`).
