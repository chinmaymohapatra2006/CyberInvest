# CyberInvest AI — Development Roadmap

## Overview

CyberInvest AI follows a strict phased engineering progression: **Foundation & Security -> Deterministic Agent & Investigation Tools -> Desktop Packaging & Local Model Integration**. Each phase has concrete exit criteria that must be verified by automated tests before moving forward.

---

## Phase 0 — Architecture & Security Blueprint (Current Stage)
- **Scope:** Environment inspection, technology evaluation, module boundary design, database schema design, threat modeling, and architecture documentation (`PROJECT_OVERVIEW.md` through `ARCHITECTURE_DECISIONS.md`).
- **Exit Criteria:** All 10 architectural blueprints reviewed and approved; zero application code or premature model/OCR implementations created.

---

## Phase 1 — Core Foundation, Security, Cases, Evidence Integrity & Deterministic Agent Shell
- **Goal:** Working, secure, model-free core platform with strict RBAC, case isolation, evidence hashing, task lifecycle, and React UI over localhost.
- **Deliverables:**
  1. **Project Scaffolding & Pinning:** `pyproject.toml`, hashed lockfile, `alembic.ini`, PostgreSQL local cluster setup, `pytest` test suite.
  2. **Database & Audit Foundation:** Alembic initial migrations for all Phase 1 tables; `cyberinvest_migrator` vs `cyberinvest_app` roles; `audit_logs` immutability triggers and hash-chain verification CLI/service.
  3. **Security Layer (`security`):** Argon2id password hashing, CLI Admin bootstrap, opaque session tokens, CSRF protection, 30-minute inactivity lock + password unlock, login rate limiting, deny-by-default `AuthorizationService` enforcing strict `IO` vs `ADMIN` separation.
  4. **Case & Evidence Integrity (`cases`, `evidence`):** Case CRUD + officer assignment; manual folder registration; `PathGuard` (traversal, symlink, Windows NTFS junction/reparse point protection); streaming read-only SHA-256 ingestion and `evidence_hash_history` ledger.
  5. **Deterministic Agent Core (`agent`):** `AgentController`, `ToolRegistry`, `TaskManager` (create, status, pause, resume, cancel), `WorkflowOrchestrator`, plus built-in deterministic inventory/integrity verification tools.
  6. **Layer A React/TS UI (Dev Mode):** Login, 30-min lock screen, Admin dashboard (users, roles, audit viewer/verifier/export, config), IO dashboard (cases, evidence folders/inventory, integrity verify, task controls).
- **Exit Criteria:**
  - All negative RBAC tests pass (`ADMIN` gets `403` on every case/evidence/task route; `IO` gets `403` on every admin route).
  - Cross-case leakage tests pass; path traversal and Windows junction escape tests pass.
  - Tampered audit row causes `verify_chain()` to fail immediately.
  - 30-minute inactivity lock blocks protected API calls with `423` until password re-auth.

---

## Phase 2 — Deterministic Investigation Tools & Document Generation
- **Goal:** Full deterministic cybercrime data processing and reporting with zero LLM dependency.
- **Deliverables:**
  1. **Deterministic Parsers (`tools`):** Bounded, safe parsers for CSV, XLSX (`openpyxl`), PDF text (`pypdf`/`PyMuPDF`), JSON, and structured log files—each checking evidence SHA-256 pre-execution and tagging every record with `source_file_id`, `source_sha256`, and `source_locator` (row/sheet/page).
  2. **Normalization & Investigation Calculations:** Deterministic entity extraction (phone numbers, UPI IDs, bank account references, IP addresses, timestamps in UTC) via explicit rules/regexes, Pandas-based financial flow totals, timeline sorting, and cross-file deterministic correlation within a single case.
  3. **Structured Document Generator:** Deterministic generation of investigation summary reports (DOCX/PDF/JSON) stored strictly in the isolated case output directory with output SHA-256 hashes recorded.
  4. **Optional Offline OCR (only if explicitly approved in Phase 2 scope):** Sandboxed/bounded local OCR for scanned PDFs/images, strictly tagged with source page provenance.
  5. **UI Enhancements:** Normalized record explorer, correlation matrix view, provenance drill-down (click finding -> see exact file + row/page), and document download/preview.
- **Exit Criteria:**
  - Golden-file deterministic tests pass reproducibly (identical inputs yield identical outputs).
  - Modified evidence file halts pipeline with `INTEGRITY_MISMATCH`.
  - Memory stays comfortably within 16 GB RAM budget on large synthetic test datasets.

---

## Phase 3 — Desktop Packaging (Tauri v2) & Optional Layer F Local Model Integration
- **Goal:** Native Windows desktop distribution and controlled local AI assistance.
- **Deliverables:**
  1. **Tauri v2 Desktop Shell:** Install Rust toolchain & MSVC Build Tools; configure strict `capabilities/*.json` (native directory picker only, no shell/arbitrary FS access), sidecar lifecycle for FastAPI, and local PostgreSQL startup health check.
  2. **Layer F Model Boundary (`model_boundary`):** Implement `ModelProvider` contract and local quantized model adapter (e.g., 3B–7B GGUF `Q4_K_M` tuned for 16 GB RAM / CPU+iGPU) with verified weights SHA-256 checksum.
  3. **Case-Scoped Investigation Assistant:** IO chat panel backed by `AgentController`, where model retrieves strictly case-scoped context and proposes registered tools subject to Layer B validation and IO confirmation.
  4. **Security & Prompt-Injection Hardening:** Automated adversarial prompt-injection tests confirming malicious evidence text cannot trigger unauthorized tools, cross-case reads, or path escapes.
- **Exit Criteria:**
  - Application runs completely offline on target Intel i5-13420H / 16 GB RAM Windows machine.
  - All Phase 1–2 deterministic workflows continue working identically if the model is disabled or unloaded.

---

## Phase 4 — Hardening, Installer Verification & Operational Readiness
- **Scope:** Dependency vulnerability audit (`pip-audit`, `npm audit`), automated backup/restore drills, Windows installer packaging, performance profiling, and forensic audit export sign-off.
