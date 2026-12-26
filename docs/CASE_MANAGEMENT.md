# Case Management (`backend/app/cases/` & `/api/v1/cases`)

## Overview

CyberInvest AI provides backend-enforced case management strictly for authorized Investigating Officers (`IO`). Administrators (`ADMIN`) are prohibited from accessing case routes (`HTTP 403`).

## API Endpoints (`/api/v1/cases`)

| Method | Path | Purpose | AuthZ |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/cases/dashboard` | Authorized status counts & up to 5 recent cases | `IO` (`Permission.CASE_ACCESS`) |
| `GET` | `/api/v1/cases` | Paginated, filtered, sorted, searched IO cases | `IO` (`Permission.CASE_ACCESS`) |
| `POST` | `/api/v1/cases` | Create case (atomic assignment, history, idempotency) | `IO` + CSRF |
| `GET` | `/api/v1/cases/{case_id}` | Case details, creator info, and immutable history | `IO` + Case Assignment |
| `PATCH` | `/api/v1/cases/{case_id}` | Controlled update with optimistic concurrency | `IO` + Case Assignment + CSRF |
| `POST` | `/api/v1/cases/{case_id}/status` | Validated status transition | `IO` + Case Assignment + CSRF |
| `POST` | `/api/v1/cases/{case_id}/reopen` | Explicit reopen from `CLOSED` with reason | `IO` + Case Assignment + CSRF |

## Validation & Uniqueness Policy

- **Primary Key:** Internal UUID (`cases.id`), never the crime number.
- **Crime Number Policy:** Normalized uppercase (`^[A-Z0-9][A-Z0-9/_-]{1,63}$`). Uniqueness is scoped to `(district, police_station, crime_number)` via `cases.normalized_crime_key`, allowing distinct stations/districts to share crime numbers while preventing duplicates within the same jurisdiction.
- **Idempotency:** Optional `idempotency_key` (`unique (created_by_id, idempotency_key)`) prevents duplicate case creation from retries/double-clicks.
- **Concurrency:** Optimistic locking (`version` column checked on every `PATCH`, `/status`, and `/reopen`) rejects stale concurrent edits with `409 CASE_VERSION_CONFLICT`.
