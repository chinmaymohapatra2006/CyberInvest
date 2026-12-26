# Analysis & Correlation Security Architecture

## 1. Access Control & Role Boundaries

- **Two New Permissions (`backend/app/security/authorization.py`):**
  - `Permission.INVESTIGATION_ANALYSIS`: assigned solely to `Role.IO`.
  - `Permission.CROSS_CASE_CORRELATION`: assigned solely to `Role.IO`.
- **Administrator Deny Policy:** `Role.ADMIN` receives `HTTP 403` on all `/api/v1/cases/{case_id}/analysis/*`, `/api/v1/analysis/cross-case`, and `/api/v1/agent/tools` endpoints.
- **Anti-IDOR Case Isolation:** `AnalysisJobManager` validates every operation through `CaseAuthorizationService.authorize_case_access()`. Unassigned IOs receive uniform `404 CASE_NOT_FOUND` without disclosing whether a case ID exists.
- **Composite Foreign Keys:** `analysis_results.(job_id, case_id)` references `analysis_jobs.(id, case_id)` at the database level so findings can never cross case boundaries.

## 2. Injection & Parameter Hardening

- **Parameterized SQL:** All queries in `AnalysisDataRetriever` use SQLAlchemy Core/ORM bound `select()` clauses — zero raw SQL string interpolation.
- **Strict Input Schemas:** `AnalysisParametersInput` sets `extra="forbid"`, maximum string lengths, integer bounds (`top_n` `1..100`, `window_minutes` `1..1440`, `gap_hours_threshold` `1..720`), and date ordering (`date_from <= date_to`).

## 3. Data Quality, Cancellation & Integrity Safety

- Source evidence is queried read-only from parsed tables (`validation_outcome != 'REJECTED'`). Underlying files whose SHA-256 baseline changed (`integrity_status == 'CHANGED'`) trigger explicit warnings inside the job output.
- Mid-run cancellation (`cancel_requested = True`) deletes partial rows and transitions cleanly to `CANCELLED` without partial persistence.
- Interrupted jobs (`QUEUED`/`RUNNING`) left behind on shutdown are safely transitioned to `FAILED` during startup via `AnalysisJobManager.recover_interrupted_jobs()`.
- Ordinary application logs (`cyberinvest.analysis`) and `audit_events` metadata record only IDs, types, counts, and durations — never phone numbers, bank narrations, or subscriber names.
