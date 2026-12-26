# Deterministic Investigation Analysis & Correlation Engine Architecture

## Overview

`backend/app/analysis/` implements CyberInvest AI's deterministic digital forensics analysis and correlation engine without AI model inference, cloud services, or heuristic guilt scoring. Every computation executes deterministically over case-scoped parsed evidence (`parsed_cdr_records`, `parsed_ipdr_records`, `parsed_caf_records`, `parsed_bank_transactions`) and records reproducible parameters and source provenance.

## Module Separation

- `app/analysis/contracts.py`: `FindingCategory`, `AnalysisType`, `ALGORITHM_VERSIONS`, `AnalysisSourceRef`, `AnalysisFinding`, and `AnalysisExecutionOutcome`.
- `app/analysis/data_access.py`: Parameterized SQLAlchemy `AnalysisDataRetriever` returning slotted read-only row projections (`CdrRow`, `IpdrRow`, `CafRow`, `BankRow`) with UTC normalization, rejected-row exclusion, and active `CaseAssignmentModel` filtering for cross-case queries.
- `app/analysis/provenance.py`: `build_source_ref`, `deduplicate_source_refs`, and `enforce_finding_provenance`.
- `app/analysis/validation.py`: Parameter bound checks, Decimal-string formatting, neutrality validation, and mandatory provenance enforcement.
- `app/analysis/algorithms/`:
  - `cdr_profile.py`: `analyze_number_profile`, `analyze_contact_frequency`, `analyze_time_activity`, `analyze_imei_imsi`, `analyze_cell_towers`.
  - `ipdr_analysis.py`: `analyze_ipdr`.
  - `bank_analysis.py`: `analyze_bank_transactions` (strict `decimal.Decimal` arithmetic).
  - `correlation.py`: `correlate_cdr_and_bank`, `correlate_ipdr_with_case`, `correlate_cross_case_authorized`.
- `app/analysis/service.py`: `AnalysisJobManager` coordinating RBAC (`Permission.INVESTIGATION_ANALYSIS`, `Permission.CROSS_CASE_CORRELATION`), `CaseAuthorizationService`, job states (`QUEUED`, `RUNNING`, `COMPLETED`, `COMPLETED_WITH_WARNINGS`, `FAILED`, `CANCELLED`), mid-run cancellation, idempotent retries, startup interrupted-job recovery, and `AuditService` integration.
- `app/agent/tools.py`: Registers 8 Prompt 8 tools (`analysis.number_profile`, `analysis.contact_frequency`, `analysis.time_activity`, `analysis.imei_imsi`, `analysis.ipdr`, `analysis.bank`, `analysis.correlate_cdr_bank`, `analysis.cross_case`) delegating directly to `AnalysisJobManager`.
- `frontend/src/features/analysis/CaseAnalysisPage.tsx`: IO analysis dashboard displaying neutral finding categories, limitations, hourly bar visualizations, job history/retry/cancel, and expandable provenance references.

## Measured Scale Benchmark (Local Windows SQLite)

Evaluated in `backend/tests/test_analysis_integration_and_benchmark.py::test_analysis_100k_cdr_benchmark` across **100,000** persisted `ParsedCdrRecordModel` rows (`NUMBER_PROFILE` filtering 10,000 calls + full 100k-row `TIME_ACTIVITY` + full 100k-row `CONTACT_FREQUENCY` scans with `tracemalloc` active):

- **Measured Elapsed Time:** `23.48s`
- **Measured Python Traced Peak Memory:** `154.80 MiB`
- **Query Indexes (`0008_analysis_and_correlation`):** Dedicated composite indexes `ix_cdr_case_called`, `ix_cdr_case_ts`, `ix_cdr_case_imei`, `ix_cdr_case_imsi`, `ix_ipdr_case_srcip`, `ix_bank_case_date`, and `ix_caf_case_mobile`.
