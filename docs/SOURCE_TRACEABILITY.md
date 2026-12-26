# Source Traceability & Provenance (`provenance.py`)

Every record inserted into `parsed_cdr_records`, `parsed_ipdr_records`, `parsed_caf_records`, `parsed_bank_transactions`, and `evidence_rejected_records` carries mandatory immutable provenance built via `make_provenance_context` and `build_common_record_kwargs`:

- `case_id`: Case scope UUID.
- `job_id`: Distinct `evidence_processing_jobs.id` created for each processing run (reprocessing never overwrites earlier runs).
- `evidence_file_id`: Foreign key to `evidence_files.id` via composite FK `(evidence_file_id, case_id)`.
- `source_filename`: Original evidence filename.
- `source_relative_path`: Relative path inside the case's assigned evidence folder (omitting arbitrary host drive prefixes in ordinary API DTOs).
- `source_row_number`: 1-based row number in CSV/XLSX/XLS (or text line reference).
- `source_page_number`: 1-based PDF page number for text-based PDF extraction.
- `parser_name` & `parser_version`: Exact registered parser identifier and semantic version (e.g., `csv_cdr_parser v1.0.0`).
- `source_sha256`: SHA-256 hex digest verified immediately before parsing against the Prompt 5 baseline.
- `processed_at`: UTC timestamp of record extraction.

No extracted or rejected record is stored without full provenance links back to the exact original file bytes and row/page location.
