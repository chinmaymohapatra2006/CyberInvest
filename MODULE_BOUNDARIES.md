# CyberInvest AI — Module Boundaries

## 1. Modularity & Coupling Rules

1. **Unidirectional Dependency Graph:** Lower layers never import higher layers.
   - `api` -> `security`, `cases`, `evidence`, `agent`, `audit`
   - `agent` -> `security` (context validation), `tools`, `audit`, `db`, `model_boundary` (optional interface only)
   - `tools` -> `evidence` (read-only path/hash verification contracts), `db` (output persistence)
   - `security`, `cases`, `evidence`, `audit` -> `db`
2. **No Circular Imports & No Shared Mutable Globals:** All services receive dependencies via explicit constructor injection (FastAPI `Depends` or app container wired once at startup).
3. **Schema-First Interfaces:** Every cross-module call accepts and returns immutable/validated Pydantic DTOs or typed dataclasses, never raw SQLAlchemy ORM instances or raw HTTP `Request` objects.
4. **Replaceability Guarantee:** Swapping PostgreSQL repositories, changing the desktop shell, or plugging in a local LLM implementation affects only the owning module behind its documented Protocol/interface.

---

## 2. Module Specification Matrix

### Module 1: `config` (Configuration & Secrets)
- **Responsibility:** Load, validate, and expose immutable local runtime settings (loopback host/port, DB DSN, DPAPI-decrypted secrets, session timeout, worker pool limits, output root path).
- **Public Interface:** `AppSettings` (frozen Pydantic `BaseSettings`), `load_settings() -> AppSettings`.
- **Dependencies:** Standard library, `pydantic`, Windows DPAPI wrapper (`ctypes`/Win32).
- **Data Ownership:** Local encrypted configuration file; owns no DB tables.
- **Security Requirements:** Never log secret fields (`SecretStr`); fail startup cleanly on missing/invalid config.
- **Error Handling:** Raises `ConfigurationError` at boot before server binds port.
- **Testing Strategy:** Unit tests with temp config files and mocked secret store verifying defaults, missing-key failures, and loopback-only enforcement.
- **Replaceability:** Any secret backend (DPAPI, keyring) can replace the loader while keeping `AppSettings` unchanged.

### Module 2: `db` (Persistence & Migrations)
- **Responsibility:** Manage PostgreSQL connection pools, Alembic schema migrations, transaction boundaries, and low-level repository base helpers.
- **Public Interface:** `DatabaseManager` (`session_scope()`, `health_check()`), ORM models, typed Repository classes.
- **Dependencies:** `config`, `sqlalchemy`, `psycopg`, `alembic`.
- **Data Ownership:** Schema lifecycle and connection pool.
- **Security Requirements:** Parameterized queries only; separate `migrator` vs `app` credentials; sets PostgreSQL session context (`app.current_user_id`, `app.current_role`) per transaction for RLS.
- **Error Handling:** Translates driver exceptions into typed `PersistenceError`, `IntegrityConflictError`, `DatabaseUnavailableError`.
- **Testing Strategy:** Integration tests against an isolated test PostgreSQL database verifying migrations, constraints, and `audit_logs` immutability triggers.
- **Replaceability:** Repository interfaces isolate SQLAlchemy queries from business services.

### Module 3: `audit` (Tamper-Evident Audit Service)
- **Responsibility:** Atomically append hash-chained audit events and verify chain integrity; export audit logs for Admins.
- **Public Interface:** `AuditService.record(event: AuditEventInput) -> AuditRecord`, `AuditService.query(filter: AuditQuery, actor: ActorContext) -> Page[AuditRecord]`, `AuditService.verify_chain() -> AuditVerificationResult`, `AuditService.export_signed(filter: AuditQuery, actor: ActorContext) -> Path`.
- **Dependencies:** `db`, `hashlib`, `json`.
- **Data Ownership:** `audit_logs` table (append-only).
- **Security Requirements:** Rejects sensitive payloads via field allowlist; serializes writes via DB advisory lock or serializable sequence allocation so `prev_hash` chain never forks.
- **Error Handling:** Raises `AuditWriteError` (causes parent sensitive operation to fail closed—never silently drop audit logs).
- **Testing Strategy:** Unit tests for canonical hashing; integration tests simulating row tampering/deletion and confirming `verify_chain()` detects corruption.
- **Replaceability:** Storage backend or signature algorithm can be upgraded inside `AuditService` without touching callers.

### Module 4: `security` (Authentication, Sessions, RBAC, Case Authorization)
- **Responsibility:** Argon2id password hashing, Admin bootstrap, opaque session lifecycle, 30-minute inactivity locking, CSRF validation, and centralized deny-by-default `AuthorizationService`.
- **Public Interface:** `AuthService` (`login`, `unlock`, `logout`, `authenticate_session`, `bootstrap_admin`), `UserAdminService` (`create_user`, `set_role`, `set_active`), `AuthorizationService.authorize(actor, permission, case_id=None) -> AuthorizedContext`.
- **Dependencies:** `config`, `db`, `audit`, `argon2-cffi`.
- **Data Ownership:** `users`, `user_sessions`, `system_state` (bootstrap flag).
- **Security Requirements:** Backend-only role resolution; `ADMIN` explicitly denied all case/evidence/tool/chat permissions; rate-limited login/unlock; session invalidation on privilege changes.
- **Error Handling:** `AuthenticationError (401)`, `SessionLockedError (423)`, `AuthorizationError (403)`, `AccountLockedError (429)`.
- **Testing Strategy:** Extensive negative-path unit & API tests for every `(role, endpoint)` combination, 30-minute lock expiry boundary, and privilege escalation attempts.
- **Replaceability:** Password hash parameters or session token format can change internally without altering `ActorContext` / `AuthorizedContext`.

### Module 5: `cases` (Case Management & Case Isolation)
- **Responsibility:** Create, update, list, close, and assign `IO` users to cases; enforce strict case-level data isolation.
- **Public Interface:** `CaseService` (`create_case`, `get_case`, `list_cases_for_actor`, `assign_officer`, `archive_case`).
- **Dependencies:** `security` (`AuthorizationService`), `db`, `audit`.
- **Data Ownership:** `cases`, `case_assignments`.
- **Security Requirements:** Requires `AuthorizedContext` with `IO` role and active assignment; `ADMIN` calls fail with `403`. Every query filters by `case_id` + assigned officer.
- **Error Handling:** `CaseNotFoundError (404)` / `AuthorizationError (403)` (avoid leaking existence of unauthorized cases by returning consistent `403/404` policy).
- **Testing Strategy:** Cross-case access tests ensuring IO-A cannot read, list, modify, or assign IO-B's unauthorized case.
- **Replaceability:** Pure service layer over `CaseRepository`.

### Module 6: `evidence` (Evidence Inventory, Path Guard & Integrity)
- **Responsibility:** Register IO-selected evidence folders, safely enumerate files, compute and store initial/verified SHA-256 hashes, detect file tampering, and provide safe read-only file streams to approved tools.
- **Public Interface:** `EvidenceService` (`register_root_folder`, `scan_inventory`, `list_evidence`, `verify_file_integrity`, `open_verified_readonly(case_id, file_id, actor)`).
- **Dependencies:** `security`, `cases`, `db`, `audit`, `pathlib`, `hashlib`.
- **Data Ownership:** `case_evidence_roots`, `evidence_files`, `evidence_hash_history`.
- **Security Requirements:** Read-only OS opens (`'rb'`); strict `PathGuard` blocking traversal, symlinks, NTFS junctions, and reserved device names; pre-processing SHA-256 verification required before opening for tools.
- **Error Handling:** `PathSecurityViolation`, `EvidenceIntegrityMismatchError`, `EvidenceNotFoundError`.
- **Testing Strategy:** Path traversal fuzz tests (`..\`, URL-encoded, mixed slashes), symlink/junction escape tests on Windows, and file-modification detection tests.
- **Replaceability:** Hashing or metadata extraction internals can evolve behind `open_verified_readonly` without changing tool callers.

### Module 7: `agent` (Deterministic AI Agent System)
- **Responsibility:** Manage approved tool definitions (`ToolRegistry`), orchestrate multi-step deterministic investigation workflows (`WorkflowOrchestrator`), manage task lifecycle (`PENDING`, `RUNNING`, `PAUSED`, `COMPLETED`, `FAILED`, `CANCELLED`), and optionally mediate structured tool proposals from Layer F.
- **Public Interface:** `AgentController` (`submit_workflow`, `pause_task`, `resume_task`, `cancel_task`, `get_task_status`, `submit_natural_language_request` [Phase 3+]).
- **Dependencies:** `security`, `cases`, `evidence`, `tools`, `audit`, `db`, optional `model_boundary`.
- **Data Ownership:** `investigation_tasks`, `task_steps`, `case_chat_sessions` (Phase 3+, strictly case-scoped).
- **Security Requirements:** Never bypasses `AuthorizationService`; re-validates tool permission, case access, and Pydantic tool arguments prior to every step; isolates task state per `case_id`.
- **Error Handling:** `UnknownToolError`, `ToolValidationError`, `TaskStateTransitionError`, `TaskCancelledError`.
- **Testing Strategy:** State machine transition tests, cancellation/pause/resume checkpoint tests, and mocked/invalid tool-proposal rejection tests.
- **Replaceability:** Workflow engine is decoupled from tool implementations via `BaseTool` interface and from LLMs via `ModelProvider` Protocol.

### Module 8: `tools` (Deterministic Investigation Tools — Implemented in Phase 2)
- **Responsibility:** Independent, deterministic, read-only-evidence tools: file inventory, hashing, file parsing (CSV/XLSX/PDF/JSON/logs), data normalization with source provenance, investigation calculations/correlation, and structured document generation.
- **Public Interface:** `BaseTool` protocol (`spec() -> ToolSpec`, `execute(ctx: ToolExecutionContext, params: BaseModel) -> ToolResult`).
- **Dependencies:** `evidence` (`open_verified_readonly`), `config` (case output directory), `pandas`, `pypdf`/`PyMuPDF`, `openpyxl`.
- **Data Ownership:** `normalized_records`, `correlation_results`, `generated_documents` (all strictly `case_id`-keyed).
- **Security Requirements:** Never accept raw filesystem paths from caller—receive only validated `(case_id, evidence_file_id)` resolved via `evidence`; write outputs solely into `<output_root>/<case_id>/`.
- **Error Handling:** `MalformedEvidenceError`, `ToolTimeoutError`, `OutputWriteError`.
- **Testing Strategy:** Golden-file unit tests with synthetic dummy evidence files verifying exact calculations, provenance tags (`file_id`, `row`/`page`), and malformed-file resilience.
- **Replaceability:** Each tool is self-contained; adding or swapping a parser (e.g., `pypdf` vs `PyMuPDF`) requires changing only that tool module.

### Module 9: `model_boundary` (Future Model Integration — Optional, Phase 3+)
- **Responsibility:** Define provider-neutral interface (`ModelProvider`), request/response schemas, capability flags, health checks, timeout/cancellation wrappers, and `ToolProposal` parsing.
- **Public Interface:** `ModelProvider` Protocol, `ModelRequest`, `ModelResponse`, `ModelMetadata`, `ModelCapabilities`, `ModelError` hierarchy.
- **Dependencies:** `pydantic`, standard library (`abc`, `typing`). **Zero** imports from `cases`, `evidence`, `db`, or `tools`.
- **Data Ownership:** None (stateless boundary; runtime adapter may cache loaded weights in-process).
- **Security Requirements:** Adapter has zero filesystem, DB, or OS shell handles; enforces `max_output_tokens`, timeouts, and JSON-schema parsing of tool proposals.
- **Error Handling:** `ModelUnavailableError`, `ModelTimeoutError`, `ModelCancelledError`, `ModelSchemaError`.
- **Testing Strategy:** Contract tests using a clearly labelled `TestStubModelProvider` (only in `tests/`) validating timeouts, cancellation, and rejection of malformed outputs.
- **Replaceability:** Swap llama.cpp / HuggingFace / ONNX Runtime adapter by implementing `ModelProvider` with zero edits to `agent` or `api`.

### Module 10: `api` (Layer B HTTP Surface)
- **Responsibility:** Expose versioned FastAPI routers (`/api/v1/...`), enforce CSRF/CORS/security headers, map domain exceptions to safe HTTP status codes, and return typed Pydantic response schemas.
- **Public Interface:** OpenAPI-documented REST + SSE endpoints partitioned into `/auth`, `/admin`, `/cases`, `/evidence`, `/tasks`, `/documents`.
- **Dependencies:** `security`, `cases`, `evidence`, `agent`, `audit`.
- **Data Ownership:** HTTP DTOs only.
- **Security Requirements:** `extra='forbid'` on all input schemas; strict separation between `/admin/*` (`ADMIN` only) and `/cases/*` (`IO` only); global exception handler strips internal tracebacks.
- **Error Handling:** Standardized JSON `{ "error_code": "...", "message": "...", "correlation_id": "..." }`.
- **Testing Strategy:** FastAPI `TestClient` integration tests verifying auth, lockouts, RBAC boundaries, CSRF checks, and schema rejection.
- **Replaceability:** Transport (HTTP REST vs local IPC) can be changed without altering any domain service.
