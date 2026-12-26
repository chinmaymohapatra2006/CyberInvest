# Case Database Schema (`backend/app/database/case_models.py` & `0003_case_management`)

Case management tables are isolated in `case_models.py` and created by Alembic revision `0003_case_management`. No original evidence files or evidence-processing tables live here.

## Tables & Relationships

### `cases`
- `id` `VARCHAR(36) PRIMARY KEY`
- `crime_number` `VARCHAR(64) NOT NULL`
- `incident_date` `DATE NOT NULL`
- `police_station` `VARCHAR(128) NOT NULL`
- `district` `VARCHAR(128) NOT NULL`
- `normalized_crime_key` `VARCHAR(320) UNIQUE NOT NULL`
- `description` `TEXT NOT NULL`
- `status` `VARCHAR(32) NOT NULL` (`OPEN | UNDER_INVESTIGATION | ON_HOLD | CLOSED`)
- `created_by_id` `VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE RESTRICT`
- `assigned_io_id` `VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE RESTRICT`
- `version` `INTEGER NOT NULL CHECK (version >= 1)`
- `idempotency_key` `VARCHAR(128) NULL` (`UNIQUE (created_by_id, idempotency_key)`)
- `created_at`, `updated_at`, `last_activity_at`, `last_accessed_at` (`TIMESTAMPTZ`, UTC)

### `case_assignments`
- `id` `VARCHAR(36) PRIMARY KEY`
- `case_id` `VARCHAR(36) NOT NULL REFERENCES cases(id) ON DELETE CASCADE`
- `user_id` `VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE RESTRICT`
- `assignment_role` `VARCHAR(24) NOT NULL` (`LEAD_IO | ASSIGNED_IO`)
- `is_active` `BOOLEAN NOT NULL`
- `assigned_at` `TIMESTAMPTZ NOT NULL`
- `UNIQUE (case_id, user_id)` + index `(user_id, is_active, case_id)`

### `case_history_events`
- `id` `VARCHAR(36) PRIMARY KEY`
- `case_id` `VARCHAR(36) NOT NULL REFERENCES cases(id) ON DELETE RESTRICT`
- `actor_id` `VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE RESTRICT`
- `event_type` `VARCHAR(64) NOT NULL` (`CASE_CREATED`, `CASE_UPDATED`, `STATUS_CHANGED`, `CASE_REOPENED`, `CASE_ACCESSED`)
- `occurred_at` `TIMESTAMPTZ NOT NULL`
- `summary` `VARCHAR(512) NOT NULL`
- `changes_json` `TEXT NOT NULL`
- `result` `VARCHAR(16) NOT NULL` (`SUCCESS | DENIED | FAILURE`)
