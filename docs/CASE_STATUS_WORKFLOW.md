# Case Status Workflow (`app/cases/status_policy.py`)

Status lifecycle rules live in `app/cases/status_policy.py`, independent of database and UI code.

## Allowed Statuses & Transitions

- New cases always start as `OPEN`.
- Allowed transitions via `POST /api/v1/cases/{case_id}/status`:
  - `OPEN` -> `UNDER_INVESTIGATION`, `ON_HOLD`, `CLOSED`
  - `UNDER_INVESTIGATION` -> `OPEN`, `ON_HOLD`, `CLOSED`
  - `ON_HOLD` -> `OPEN`, `UNDER_INVESTIGATION`, `CLOSED`
  - `CLOSED` -> *(none; direct edits and direct status changes are blocked with `409 Conflict`)*

## Explicit Reopening (`POST /api/v1/cases/{case_id}/reopen`)

- Only `CLOSED` cases can be reopened (`OPEN` or `UNDER_INVESTIGATION`).
- Requires a mandatory `reason` (10–500 characters) and valid `expected_version`.
- Records actor ID, username, timestamp, target status, and reason in immutable `case_history_events` and emits `CASE_REOPENED` in `audit_events`.
