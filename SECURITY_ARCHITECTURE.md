# CyberInvest AI — Security Architecture

> **Security Posture Disclaimer:** CyberInvest AI applies defense-in-depth controls across authentication, authorization, database access, filesystem isolation, and tamper-evident auditing. These controls substantially reduce risk but **cannot guarantee zero vulnerabilities**, especially against an attacker with local Windows administrator/SYSTEM compromise on the host workstation.

---

## 1. Security Boundaries and Trust Zones

1. **Untrusted Zone — Layer A (Desktop UI / Browser DOM):** Treated as completely untrusted by the backend. Role flags, case IDs, and file paths sent from UI are validated on every request.
2. **Primary Enforcement Boundary — Layer B (FastAPI Security Middleware & Policy Engine):** Sole authority for authentication, session state, inactivity locking, RBAC, case-level access control, CSRF verification, and input validation.
3. **Controlled Execution Zone — Layers C & D (Agent & Deterministic Tools):** Executes only pre-registered tools within validated case/folder bounds under an `ExecutionContext`.
4. **Untrusted Proposal Source — Layer F (Future Local Model):** Treated as untrusted input—equivalent to unvalidated user suggestions. Model outputs and `ToolProposal` objects never bypass Layer B validation.
5. **Protected Data Zone — Layer E (PostgreSQL + Evidence Store):** Protected by OS file permissions, read-only evidence access, least-privilege DB roles, and hash-chained audit logs.

---

## 2. Authentication Architecture

### 2.1 Local Account Model & Admin Bootstrap
- **No Public Registration:** Self-signup endpoints do not exist. Accounts are provisioned solely by an authenticated `ADMIN`.
- **Secure Administrator Bootstrap:**
  - On first run when `COUNT(users WHERE role = 'ADMIN') == 0`, the backend refuses normal API login and requires running the local CLI bootstrap command (`python -m cyberinvest.cli bootstrap-admin`) or entering a one-time, high-entropy 256-bit setup token generated at startup in an admin-only local initialization screen.
  - Once the initial `ADMIN` account is created, the bootstrap mechanism permanently self-disables (`bootstrap_completed = true`).
- **Password Policy:** Minimum 12 characters, checked against basic complexity/common-password rules, no password hints.

### 2.2 Password Hashing
- **Algorithm:** **Argon2id** via `argon2-cffi`.
- **Baseline Parameters (tuned for i5-13420H / 16 GB RAM):**
  - `time_cost = 3`
  - `memory_cost = 65536` (64 MiB per verification)
  - `parallelism = 4`
  - `hash_len = 32`, `salt_len = 16`
- **Verification Safeguards:** Constant-time verification via `argon2.PasswordHasher.verify`; automatic rehash on login if parameters are upgraded; per-account + IP rate limiting / exponential backoff on consecutive failed logins (e.g., temporary lockout after 5 failed attempts in 15 minutes, audited as `AUTH_LOCKOUT`).

### 2.3 Session Management & 30-Minute Inactivity Lock
- **Token Generation:** 256-bit CSPRNG token (`secrets.token_urlsafe(32)`).
- **Server-Side Storage:** Only `SHA-256(session_token)` is stored in PostgreSQL `user_sessions` (plaintext token never persisted in DB or logs).
- **Transport:** `HttpOnly`, `SameSite=Strict`, `Path=/` cookie paired with a per-session CSRF token delivered on login and required in `X-CSRF-Token` header for all `POST`/`PUT`/`PATCH`/`DELETE` requests.
- **30-Minute Inactivity Lock:**
  - `user_sessions` tracks `created_at`, `last_activity_at`, `expires_at` (absolute max lifetime e.g. 12 hours), and `is_locked` (boolean).
  - On every authenticated request, middleware checks:
    1. Token exists, is not revoked, and `now < expires_at`.
    2. If `now - last_activity_at > 1800 seconds (30 min)`, the backend sets `is_locked = TRUE` and rejects the request with `HTTP 423 Locked` (`error_code = "SESSION_LOCKED"`).
  - While `is_locked == TRUE`, **only** `POST /api/v1/auth/unlock`, `POST /api/v1/auth/logout`, and `GET /api/v1/auth/session` are permitted.
  - `POST /api/v1/auth/unlock` requires the user's password verified via Argon2id; on success, `is_locked = FALSE` and `last_activity_at = now`.
- **Session Invalidation:** Immediate server-side revocation on logout, password reset, role change, or account deactivation (`revoked_at = now`).

---

## 3. Authorization Architecture (Deny-by-Default RBAC + Case Isolation)

### 3.1 Centralized Policy Engine
All endpoints and agent tool dispatches invoke `AuthorizationService.authorize(actor, permission, case_id=None)`. Any `(role, permission)` pair not explicitly listed in the allow-matrix raises `AuthorizationError (403 Forbidden)` and records an `AUTHZ_DENIED` audit event.

### 3.2 Role Permission Matrix

| Capability / Operation | Investigating Officer (`IO`) | Administrator (`ADMIN`) |
| :--- | :---: | :---: |
| Authenticate, unlock session, change own password | Allow | Allow |
| Create case / Manage assigned cases | Allow (case-scoped) | **DENY** |
| Assign/remove evidence folders on case | Allow (assigned case) | **DENY** |
| View evidence inventory & file hashes | Allow (assigned case) | **DENY** |
| Execute approved deterministic tools / tasks | Allow (assigned case) | **DENY** |
| Pause / resume / cancel case tasks | Allow (assigned case) | **DENY** |
| Generate / view / export investigation documents | Allow (assigned case) | **DENY** |
| Future investigation chat & model proposals | Allow (assigned case) | **DENY** |
| Create / disable / manage user accounts | **DENY** | Allow |
| Assign / modify user roles | **DENY** | Allow (cannot self-demote last Admin) |
| View & export tamper-evident audit logs | **DENY** | Allow (metadata only; no case content) |
| Manage application configuration & updates | **DENY** | Allow |

### 3.3 Anti-Escalation & Case Isolation Rules
- **Backend-Derived Identity:** `actor.user_id` and `actor.role` come strictly from the server-side `user_sessions JOIN users` lookup—never from request headers, JWT claims trusted blindly, or JSON bodies.
- **No Admin Backdoor into Case Data:** `ADMIN` cannot view case titles/descriptions beyond minimal opaque UUID references in audit logs, cannot query `evidence_files`, `parsed_records`, `case_tasks`, or `generated_documents`, and cannot assign themselves case access without explicitly possessing the `IO` role (and role changes are audited and invalidate active sessions).
- **Case Assignment Check:** Even an `IO` can only access cases where `case_assignments` maps `(case_id, actor.user_id)` with an active assignment.

---

## 4. Database Security

- **Parameterized Queries Only:** All database access goes through SQLAlchemy Core/ORM bound parameters (`text()` without string interpolation forbidden by lint/code review).
- **Least-Privilege PostgreSQL Roles:**
  - `cyberinvest_migrator`: Owns schema, used exclusively by Alembic migrations during upgrade windows.
  - `cyberinvest_app`: Runtime role granted `SELECT, INSERT, UPDATE, DELETE` on operational tables, but **only `SELECT, INSERT` on `audit_logs`** (`UPDATE`, `DELETE`, `TRUNCATE` explicitly revoked + enforced by DB trigger).
- **Row-Level Security (Defense-in-Depth):** PostgreSQL RLS policies on case-scoped tables bound to session-local setting `SET LOCAL app.current_user_id` / `app.current_role` provide a second barrier behind Layer B application checks.
- **Protected Credentials:** DB password and session HMAC/signing secrets stored in Windows DPAPI-protected local config (`CryptProtectData`) or OS user-scoped secret store—never hardcoded in source or committed `.env` files.
- **Backups:** Encrypted local `pg_dump` backups initiated via Admin maintenance CLI/workflow, excluding plaintext secrets, verified by restore dry-run.

---

## 5. Filesystem & Evidence Integrity Controls

- **Manual Folder Selection:** Only folders explicitly registered by an authorized `IO` for a specific `case_id` (`case_evidence_roots`) may be accessed.
- **Canonical Path Guard (`storage/path_guard.py`):**
  1. Reject null bytes (`\x00`), control characters, and Windows reserved device names (`CON`, `PRN`, `AUX`, `NUL`, `COM1..9`, `LPT1..9`).
  2. Reject relative paths and `..` segments before resolution.
  3. Walk every path component from the registered root to target and **reject any symlink, hardlink anomaly (where policy restricts), or Windows NTFS junction / reparse point** (`FILE_ATTRIBUTE_REPARSE_POINT`).
  4. Resolve canonical path (`Path.resolve(strict=True)`) and verify `resolved.is_relative_to(approved_root_resolved)`.
- **Read-Only Evidence Handling:** Files opened strictly with `'rb'`. Application never writes, renames, touches timestamps, or creates sidecar files inside evidence folders.
- **SHA-256 Verification Pipeline:**
  - Initial registration streams file bytes in 1 MiB chunks to compute `initial_sha256` and stores an entry in `evidence_files` and `evidence_hash_history`.
  - Every tool execution recomputes SHA-256 before reading content for parsing. Mismatches abort processing on that file, set status `INTEGRITY_MISMATCH`, and emit a `CRITICAL` audit record.
- **Generated Output Isolation:** Reports and normalized exports are written only under a separate, app-managed output root (`<app_data>/cases/<case_id>/outputs/`) using UUID-based safe filenames rather than user-supplied filenames.

---

## 6. Local API, Input Validation, and Logging Hygiene

- **Network Binding:** FastAPI binds strictly to `127.0.0.1`.
- **CORS:** Disabled in production Tauri mode or restricted strictly to the exact loopback origin (`tauri://localhost` / `http://127.0.0.1:<ui_port>`) with `allow_credentials=True` and explicit method/header allowlists (never `*`).
- **CSRF Protection:** `SameSite=Strict` cookie + mandatory `X-CSRF-Token` validation on state-changing requests.
- **Input Validation & Output Encoding:** Strict Pydantic v2 models (`extra='forbid'`), max file size / max row / max string length bounds; React escapes rendered text by default (`dangerouslySetInnerHTML` prohibited); safe XML/HTML parsers (`defusedxml`) for document formats.
- **Error Handling:** API returns structured error codes and correlation IDs (`ERR-xxxx`); stack traces, SQL errors, and filesystem paths are never exposed to the UI.
- **Log Hygiene:** Standard application logs (`app.log`) **must never** record evidence contents, parsed financial/call records, passwords, session tokens, or case narratives—only structured operational metadata (`correlation_id`, `module`, `status`, `duration_ms`).

---

## 7. Tamper-Evident Audit Architecture

- **Append-Only Enforcement:** Dual-layered via PostgreSQL `REVOKE UPDATE, DELETE, TRUNCATE` on `cyberinvest_app` + `BEFORE UPDATE OR DELETE` trigger raising `insufficient_privilege`.
- **Hash Chaining:**
  - Record `n` computes `entry_hash = SHA-256(canonical_json(seq, occurred_at_utc, actor_id, actor_role, action, case_id, target_type, target_id, result, source_ref, metadata) + "|" + prev_hash)`.
  - Record `1` uses `prev_hash = "0" * 64`.
- **Required Audit Fields:** `sequence_no`, `occurred_at`, `actor_id`, `actor_role`, `action`, `case_id` (nullable for global admin events), `result` (`SUCCESS | DENIED | FAILURE`), `source_ref` (file ID / SHA-256 / correlation ID), `metadata` (strictly non-sensitive), `prev_hash`, `entry_hash`.
- **Verification:** Admin UI/CLI runs full sequential chain verification and alerts immediately if any gap in `sequence_no` or hash mismatch is detected.
