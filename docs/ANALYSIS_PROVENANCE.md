# Analysis Provenance & Traceability Architecture

Implemented in `backend/app/analysis/provenance.py` and `backend/app/database/analysis_models.py`.

## Mandatory Provenance Fields

Every persisted `AnalysisResultModel` captures:

- `case_id`, `job_id`, `analysis_type`, `result_key`, `algorithm_version`
- Exact JSON-serialized `parameters_json` and SHA-256 `parameters_hash` on `AnalysisJobModel` for bit-for-bit reproducibility
- `input_record_ids_json`: bounded list of source parsed-record primary keys
- `source_references_json`: list of deduplicated `AnalysisSourceRef` objects carrying:
  - `record_id`, `record_type` (`CDR` | `IPDR` | `CAF` | `BANK`)
  - `case_id` and `case_number`
  - `evidence_file_id`, `source_filename`, `source_relative_path`
  - `row_number` or `page_number`
  - 64-character hex `source_sha256` baseline hash
  - `processing_job_id`
  - `provenance_verified` (`bool`) and `unsupported_reason` (`str | None`)
- `executed_by_id` and UTC `executed_at`

## Unsupported Conclusion Prevention

`enforce_finding_provenance()` validates every finding prior to DB persistence:

- If a non-`INSUFFICIENT_DATA` finding lacks `input_record_ids` or contains no reference with `provenance_verified == True` (missing `evidence_file_id`, `source_filename`, 64-hex `source_sha256`, or row/page locator), it is automatically downgraded to `FindingCategory.INSUFFICIENT_DATA` with `provenance_complete: false` and an explicit `data_quality_note`.
- Provenance metadata is never fabricated.
