# CyberInvest AI — Database Design

## 1. Database Engine Selection & Justification

**Selected Engine:** **Local PostgreSQL 18.x** bound strictly to `127.0.0.1`, accessed via **SQLAlchemy 2.0 + Alembic** migrations.

| Criterion | PostgreSQL 18 (Selected) | SQLite / SQLCipher (Alternative) |
| :--- | :--- | :--- |
| **Privilege Separation** | Native DB roles allow revoking `UPDATE`/`DELETE`/`TRUNCATE` on `audit_logs` from the runtime app role (`cyberinvest_app`). | Single file-level access; any process able to `INSERT` into the DB file can also alter/delete tables unless split into separate files/daemons. |
| **Concurrency** | MVCC handles simultaneous background evidence hashing/parsing tasks and UI status queries cleanly. | Single-writer locking risks `SQLITE_BUSY` errors under concurrent task execution + audit writes. |
| **Case Isolation Defense** | Supports Row-Level Security (RLS) policies and strict composite foreign keys (`(case_id, id)`). | No native RLS; isolation depends solely on application SQL. |
| **Analytical Schema** | Native `UUID`, `TIMESTAMPTZ`, `JSONB` with GIN indexing for normalized evidence entities and provenance metadata. | Limited JSON indexing and weaker type enforcement. |
| **Local Environment** | `psql (PostgreSQL) 18.6` already present on target dev machine. | Available via `aiosqlite`, but weaker security guarantees. |

---

## 2. Database Role & Least-Privilege Model

1. **`cyberinvest_migrator`:** Owns tables and executes Alembic schema migrations only. Not used by the running API server.
2. **`cyberinvest_app`:** Runtime application role.
   - Granted `SELECT, INSERT, UPDATE, DELETE` on operational tables (`users`, `user_sessions`, `cases`, `case_assignments`, `case_evidence_roots`, `evidence_files`, `evidence_hash_history`, `investigation_tasks`, `task_steps`, `normalized_records`, `generated_documents`, `app_config`).
   - Granted **only `SELECT, INSERT`** on `audit_logs` (plus sequence usage). `UPDATE`, `DELETE`, `TRUNCATE` are explicitly revoked AND blocked by a `BEFORE UPDATE OR DELETE` trigger (`trg_audit_logs_immutable`).
   - Granted `SELECT, INSERT` on `evidence_hash_history` (immutable historical hash ledger).

---

## 3. Entity-Relationship Overview

```mermaid
erDiagram
    users ||--o{ user_sessions : "owns"
    users ||--o{ case_assignments : "assigned_to"
    cases ||--o{ case_assignments : "has_officers"
    cases ||--o{ case_evidence_roots : "has_roots"
    case_evidence_roots ||--o{ evidence_files : "contains"
    evidence_files ||--o{ evidence_hash_history : "hash_ledger"
    cases ||--o{ investigation_tasks : "runs"
    investigation_tasks ||--o{ task_steps : "checkpoints"
    cases ||--o{ normalized_records : "derives"
    evidence_files ||--o{ normalized_records : "provenance"
    cases ||--o{ generated_documents : "produces"
    users ||--o{ audit_logs : "actor"
```

---

## 4. Core Table Specifications

### 4.1 Authentication & Administration Tables

#### `users`
- `id` `UUID PRIMARY KEY`
- `username` `VARCHAR(64) UNIQUE NOT NULL`
- `display_name` `VARCHAR(128) NOT NULL`
- `password_hash` `TEXT NOT NULL` (Argon2id encoded string)
- `role` `VARCHAR(16) NOT NULL CHECK (role IN ('IO', 'ADMIN'))`
- `is_active` `BOOLEAN NOT NULL DEFAULT TRUE`
- `failed_login_count` `INTEGER NOT NULL DEFAULT 0`
- `locked_until` `TIMESTAMPTZ NULL`
- `must_change_password` `BOOLEAN NOT NULL DEFAULT FALSE`
- `created_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `updated_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`

#### `user_sessions`
- `id` `UUID PRIMARY KEY`
- `user_id` `UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`
- `token_hash` `CHAR(64) UNIQUE NOT NULL` (SHA-256 hex of opaque token)
- `csrf_token_hash` `CHAR(64) NOT NULL`
- `is_locked` `BOOLEAN NOT NULL DEFAULT FALSE` (30-min inactivity lock flag)
- `created_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `last_activity_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `expires_at` `TIMESTAMPTZ NOT NULL`
- `revoked_at` `TIMESTAMPTZ NULL`

#### `system_state` & `app_config`
- `system_state`: single-row table enforcing `bootstrap_completed BOOLEAN NOT NULL DEFAULT FALSE`, `schema_version VARCHAR(32)`.
- `app_config`: `key VARCHAR(128) PRIMARY KEY`, `value_json JSONB NOT NULL`, `updated_by UUID REFERENCES users(id)`, `updated_at TIMESTAMPTZ NOT NULL`. (Non-secret admin-managed settings such as lock timeout policy within approved bounds, default report template metadata.)

### 4.2 Case & Isolation Tables

#### `cases`
- `id` `UUID PRIMARY KEY`
- `case_number` `VARCHAR(64) UNIQUE NOT NULL`
- `title` `VARCHAR(256) NOT NULL`
- `description` `TEXT NOT NULL DEFAULT ''`
- `status` `VARCHAR(24) NOT NULL CHECK (status IN ('OPEN', 'IN_PROGRESS', 'CLOSED', 'ARCHIVED'))`
- `created_by` `UUID NOT NULL REFERENCES users(id)`
- `created_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `updated_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`

#### `case_assignments`
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id) ON DELETE CASCADE`
- `user_id` `UUID NOT NULL REFERENCES users(id)`
- `assignment_role` `VARCHAR(24) NOT NULL CHECK (assignment_role IN ('LEAD_IO', 'ASSIGNED_IO'))`
- `is_active` `BOOLEAN NOT NULL DEFAULT TRUE`
- `assigned_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `UNIQUE (case_id, user_id)`

### 4.3 Evidence Integrity & Provenance Tables

#### `case_evidence_roots`
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `root_path` `TEXT NOT NULL` (canonicalized Windows absolute path)
- `label` `VARCHAR(128) NOT NULL`
- `registered_by` `UUID NOT NULL REFERENCES users(id)`
- `registered_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `is_active` `BOOLEAN NOT NULL DEFAULT TRUE`
- `UNIQUE (case_id, root_path)`

#### `evidence_files`
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `root_id` `UUID NOT NULL REFERENCES case_evidence_roots(id)`
- `relative_path` `TEXT NOT NULL` (relative to `root_path`, no `..`)
- `file_name` `VARCHAR(255) NOT NULL`
- `file_size_bytes` `BIGINT NOT NULL CHECK (file_size_bytes >= 0)`
- `detected_mime` `VARCHAR(128) NOT NULL`
- `initial_sha256` `CHAR(64) NOT NULL`
- `last_verified_sha256` `CHAR(64) NOT NULL`
- `integrity_status` `VARCHAR(24) NOT NULL CHECK (integrity_status IN ('VERIFIED', 'INTEGRITY_MISMATCH', 'MISSING', 'UNREADABLE'))`
- `registered_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `last_verified_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `UNIQUE (case_id, root_id, relative_path)`

#### `evidence_hash_history` (Append-Only Ledger)
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `evidence_file_id` `UUID NOT NULL REFERENCES evidence_files(id)`
- `computed_sha256` `CHAR(64) NOT NULL`
- `file_size_bytes` `BIGINT NOT NULL`
- `verification_context` `VARCHAR(32) NOT NULL CHECK (verification_context IN ('INITIAL_INGEST', 'PRE_TOOL_CHECK', 'MANUAL_REVERIFY'))`
- `matched_expected` `BOOLEAN NOT NULL`
- `verified_by` `UUID NOT NULL REFERENCES users(id)`
- `verified_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`

### 4.4 Agent Task & Deterministic Results Tables

#### `investigation_tasks`
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `created_by` `UUID NOT NULL REFERENCES users(id)`
- `workflow_name` `VARCHAR(128) NOT NULL`
- `status` `VARCHAR(24) NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'PAUSED', 'COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED'))`
- `initiated_via` `VARCHAR(24) NOT NULL CHECK (initiated_via IN ('DIRECT_UI', 'MODEL_PROPOSAL'))`
- `model_proposal_id` `UUID NULL` (Phase 3+ traceability)
- `input_params_json` `JSONB NOT NULL`
- `result_summary_json` `JSONB NULL`
- `error_code` `VARCHAR(64) NULL`
- `created_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `updated_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `completed_at` `TIMESTAMPTZ NULL`

#### `task_steps`
- `id` `UUID PRIMARY KEY`
- `task_id` `UUID NOT NULL REFERENCES investigation_tasks(id) ON DELETE CASCADE`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `step_index` `INTEGER NOT NULL`
- `tool_name` `VARCHAR(128) NOT NULL`
- `status` `VARCHAR(24) NOT NULL CHECK (status IN ('PENDING', 'RUNNING', 'PAUSED', 'COMPLETED', 'FAILED', 'CANCELLED'))`
- `checkpoint_json` `JSONB NULL`
- `started_at` `TIMESTAMPTZ NULL`
- `finished_at` `TIMESTAMPTZ NULL`
- `UNIQUE (task_id, step_index)`

#### `normalized_records` (Phase 2+)
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `evidence_file_id` `UUID NOT NULL REFERENCES evidence_files(id)`
- `task_id` `UUID NOT NULL REFERENCES investigation_tasks(id)`
- `record_type` `VARCHAR(64) NOT NULL` (e.g., `TRANSACTION`, `CALL_DETAIL`, `IP_LOG`)
- `source_sha256` `CHAR(64) NOT NULL`
- `source_locator` `JSONB NOT NULL` (e.g., `{"sheet": "Sheet1", "row": 42}` or `{"page": 3, "line": 12}`)
- `normalized_data` `JSONB NOT NULL`
- `created_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`

#### `generated_documents` (Phase 2+)
- `id` `UUID PRIMARY KEY`
- `case_id` `UUID NOT NULL REFERENCES cases(id)`
- `task_id` `UUID NOT NULL REFERENCES investigation_tasks(id)`
- `document_type` `VARCHAR(64) NOT NULL`
- `title` `VARCHAR(256) NOT NULL`
- `storage_relative_path` `TEXT NOT NULL` (under isolated case output directory, never inside evidence folder)
- `output_sha256` `CHAR(64) NOT NULL`
- `created_by` `UUID NOT NULL REFERENCES users(id)`
- `created_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`

### 4.5 Tamper-Evident Audit Table

#### `audit_logs` (Append-Only, Hash-Chained)
- `sequence_no` `BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY`
- `occurred_at` `TIMESTAMPTZ NOT NULL DEFAULT NOW()`
- `actor_id` `UUID NULL REFERENCES users(id)` (`NULL` only for pre-auth/system boot events)
- `actor_role` `VARCHAR(16) NOT NULL`
- `action` `VARCHAR(64) NOT NULL`
- `case_id` `UUID NULL` (intentionally no cascade delete so audit survives even if test/archive operations occur)
- `target_type` `VARCHAR(64) NOT NULL`
- `target_id` `VARCHAR(128) NULL`
- `result` `VARCHAR(16) NOT NULL CHECK (result IN ('SUCCESS', 'DENIED', 'FAILURE'))`
- `source_ref` `VARCHAR(256) NULL` (e.g., `file_id` + `sha256` prefix, correlation ID)
- `metadata_json` `JSONB NOT NULL DEFAULT '{}'::jsonb` (strictly non-sensitive operational metadata)
- `prev_hash` `CHAR(64) NOT NULL`
- `entry_hash` `CHAR(64) NOT NULL UNIQUE`

---

## 5. Indexing, Migration, and Backup Strategy

- **Mandatory Indexes:** Composite `(case_id, ...)` B-tree indexes on all case-scoped tables; `GIN` index on `normalized_records.normalized_data` for fast deterministic correlation; `(occurred_at, action, actor_id)` indexes on `audit_logs` for Admin audit queries.
- **Controlled Migrations:** All schema changes ship solely as versioned Alembic revisions reviewed before release. App startup verifies Alembic head matches expected code version and fails closed on schema drift.
- **Backup & Recovery:** Admin maintenance workflow invokes `pg_dump --format=custom` to a restricted local backup directory paired with SHA-256 manifest of the backup archive; backups must be tested by restoring into a scratch PostgreSQL instance and running `audit_logs` chain verification.
