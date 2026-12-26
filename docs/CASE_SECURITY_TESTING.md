# Case Management & Isolation Testing (`backend/tests/` & `frontend/src/tests/`)

## Backend Test Suites

- `tests/test_case_status_policy.py`: Pure unit tests for valid transitions, `CLOSED` immutability, and reopen reason enforcement.
- `tests/test_case_management_and_isolation.py`:
  - Case creation validation (mandatory fields, future date rejection, protected field rejection), normalization, idempotency key deduplication, station+district crime number uniqueness, and Admin `403` denial.
  - Multi-IO isolation (`io_alpha` vs `io_beta`): scoped dashboard counts, search/pagination exclusion, uniform `404` anti-IDOR responses, `CASE_ACCESS_DENIED` & `AUTHZ_DENIED` audit recording, and zero leakage of case descriptions in Admin audit logs.
  - Updates, optimistic concurrency (`409 CASE_VERSION_CONFLICT`), status lifecycle, `CLOSED` edit/status blocks, and explicit reopen with reason.
- `tests/test_database.py`: Verifies Alembic upgrade through `0003_case_management` (`cases`, `case_assignments`, `case_history_events`) and clean downgrade.

## Frontend Test Suites

- `src/tests/Cases.test.tsx`: Verifies `CaseCreatePage` idempotency submission, `CaseListPage` rendering, and `CaseDetailPage` closed-case read-only + reopen form.
- `src/tests/App.test.tsx`: Verifies `IO` dashboard counts/navigation and `ADMIN` having zero case links.
