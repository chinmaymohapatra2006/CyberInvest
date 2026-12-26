# Case Isolation Strategy (`app/cases/`)

## Application & Repository Enforcement

- **Mandatory Scoping:** `CaseRepository` requires `actor_id` on every dashboard, list, search, count, and detail query, joining `case_assignments` (`user_id == actor_id AND is_active == True`).
- **No Unscoped Bulk Reads:** Pagination (`page_size <= 50`), sorting, filtering, and search counts (`total`) are executed inside parameterized SQL over the actor-scoped subquery so unauthorized cases never enter Python memory or influence totals/page counts.
- **UI State Clearing:** `CaseDetailPage` immediately clears previous case details, errors, and form drafts whenever `caseId` changes, preventing stale data display across route transitions.
- **Log & Audit Separation:** Sensitive `description` text stays inside `cases` and case-isolated `case_history_events`, never entering security `audit_events` metadata or operational application logs.

## PostgreSQL RLS Evaluation & Current Strategy

- **Evaluation:** PostgreSQL Row-Level Security (`ENABLE ROW LEVEL SECURITY` / `FORCE ROW LEVEL SECURITY` keyed off transaction-scoped `SET LOCAL app.current_user_id`) is planned as a defense-in-depth layer for PostgreSQL production deployments.
- **Current Implementation:** Because current local verification runs on SQLite (PostgreSQL service not active in the dev environment), database-level RLS policies are **not** applied in migration `0003_case_management`. Isolation is currently enforced by `CaseAuthorizationService`, `CaseRepository` mandatory `case_assignments` joins, and `extra='forbid'` DTOs.
- **Security Limitation:** Without active PostgreSQL RLS, any direct database query bypassing `CaseRepository` or connecting directly to the database outside the API could read cross-case rows.
