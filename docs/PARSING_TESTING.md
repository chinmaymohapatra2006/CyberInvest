# Evidence Parsing Testing & Benchmark Report (`PARSING_TESTING.md`)

## Test Suites

### Backend Unit Tests (`backend/tests/test_parsing_units.py`)
Verifies deterministic parsing and safety logic using synthetic inputs:
- **Pre-parse safety (`validate_format_before_parse`)**: Blocks XLSX ZIP bombs, zip-slip archive paths, container signature mismatches, empty files, and flags image files as requiring OCR (`FormatRequiresOcrError`).
- **Format readers (`CsvFormatReader`, `XlsxFormatReader`, `XlsFormatReader`, `PdfTextFormatReader`, `TextFormatReader`)**: UTF-8 BOM & column-limit checks, cooperative `ParseCancelledError`, XLSX formula non-execution (`data_only=True`), malformed XLS rejection, blank/scanned PDF detection raising `FormatRequiresOcrError`, and 1-based line streaming.
- **Normalization (`normalization.py`)**: Phone normalization preserving raw values without inventing country codes, unambiguous vs ambiguous numeric date flagging, IPv4/IPv6 scope (`PUBLIC`, `PRIVATE`, `RESERVED`), exact `Decimal` bank currency parsing, and leading-zero identifier preservation.
- **Mapping & validation**: Telecom preamble skipping (`header_row_index`), `CDR`, `IPDR`, `CAF`, and `BANK` extractors, full row/page provenance, `NEEDS_REVIEW` on single-amount bank rows without `dr_cr_indicator`, and `ParserRegistry` routing.

### Backend Integration, Isolation & Lifecycle Tests (`backend/tests/test_parsing_integration_and_isolation.py`)
Uses an isolated SQLite database upgraded via Alembic `0001` through `0005_evidence_parsing`:
- Unselected files rejected (`409`); missing explicit confirmation rejected (`422`).
- Multi-format job (`CDR` CSV with banner, `BANK` XLSX, `CAF` CSV, `IPDR` CSV, scanned `CAF` PDF) finishes `COMPLETED_WITH_WARNINGS` while preserving SHA-256 hashes of original files untouched.
- Verified row/page provenance, `Decimal` bank values, leading-zero CAF identifiers, persisted rejected records, and distinct job IDs on reprocessing.
- Tampered evidence file blocked before parsing (`409 EVIDENCE_INTEGRITY_MISMATCH`).
- Admin denied (`403`); unauthorized IO denied (`404`); composite FK constraint blocks cross-case record insertion (`IntegrityError` with SQLite `PRAGMA foreign_keys=ON`).
- Queued job cancellation via `POST /jobs/{job_id}/cancel` and interrupted `RUNNING` job cleanup via `ProcessingJobManager.recover_interrupted_jobs`.
- Audit trail records parsing events without phone numbers, account numbers, or bank narrations in event metadata.

### Measured 100,000-Row CDR Performance Benchmark
`test_benchmark_100k_cdr_rows_processing` generates a synthetic 100,000-row CDR CSV file, scans and selects it, and executes `ProcessingJobManager` end-to-end with bounded batching (`parsing_batch_insert_size = 2000`) into isolated SQLite storage on the local Windows i5-13420H development host:
- **Rows read & accepted**: `100,000` (`0` rejected)
- **Measured elapsed time**: `27.06s` (`3,696 rows/sec`) in the observed test run (`backend/tests/test_parsing_integration_and_isolation.py`).

### Frontend Tests (`frontend/src/tests/Processing.test.tsx`)
Verifies `CaseProcessingPage` renders selected files, enforces the explicit confirmation checkbox, previews and saves canonical column mappings, displays job summaries, parsed record row/SHA-256 provenance, and the `Rejected / Needs Review` tab.
