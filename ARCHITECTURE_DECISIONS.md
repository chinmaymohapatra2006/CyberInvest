# CyberInvest AI — Architecture Decisions (ADRs)

Every architectural choice below reflects CyberInvest AI's concrete target hardware (Intel Core i5-13420H, 16 GB RAM, integrated graphics, Windows), offline/local-first security posture, and strict two-component roadmap.

---

## ADR-001: Deterministic Agent System First; Language Model Optional (Phase 3+)
- **Decision:** Build Layer C (`AgentController`, `TaskManager`, `ToolRegistry`, `WorkflowOrchestrator`) and Layer D (deterministic tools) completely independent of any AI model. Introduce Layer F (`ModelProvider`) only in Phase 3+.
- **Justification:** Cybercrime investigations require reproducible, verifiable, auditable calculations and cryptographic evidence integrity. Making core workflows depend on an LLM would introduce non-determinism, 4–6 GB RAM overhead immediately, and brittle failure modes.
- **Consequences:** All Phase 1–2 workflows execute deterministically with 0% model dependency; Phase 3+ adds natural-language assistance cleanly behind `ModelProvider`.

## ADR-002: Modular Monolith Backend (Python 3.13 + FastAPI) Over Microservices
- **Decision:** Deploy the backend as a single localhost-bound FastAPI modular monolith with strict internal package boundaries rather than separate microservices.
- **Justification:** Microservices on a single 16 GB RAM Windows laptop add inter-process network attack surfaces, serialization overhead, complex startup orchestration, and debugging friction without scaling benefits. Strict Python module interfaces + DI achieve decoupling without operational bloat.
- **Consequences:** Simple single-process sidecar lifecycle; bounded worker pool handles CPU-heavy tasks without blocking HTTP requests.

## ADR-003: Custom Deterministic State Machine Over Generic Agent Frameworks
- **Decision:** Implement a small, explicit Python task state machine (`AgentController` + `TaskManager` + `ToolRegistry`) instead of LangChain, LangGraph, AutoGen, or multi-agent swarms.
- **Justification:** Generic agent frameworks pull in dozens of external dependencies, encourage opaque prompt-driven control flow, and complicate strict backend RBAC, pause/resume checkpoints, and forensic auditability.
- **Consequences:** Minimal attack surface, predictable state transitions, native cooperative cancellation, and trivial unit testing.

## ADR-004: Local PostgreSQL 18 Over SQLite as Primary Operational Database
- **Decision:** Use Local PostgreSQL 18 (`127.0.0.1` only) with SQLAlchemy 2.0 and Alembic, utilizing separate `cyberinvest_migrator` and `cyberinvest_app` roles.
- **Justification:** `psql 18.6` is already present in the target environment. PostgreSQL provides true DB-role privilege separation (revoking `UPDATE`/`DELETE`/`TRUNCATE` on `audit_logs` from the app role), Row-Level Security for defense-in-depth case isolation, concurrent MVCC writes during background tasks, and `JSONB` GIN indexing for normalized evidence records.
- **Consequences:** Slightly higher packaging complexity on end-user Windows machines (must manage/verify a local PostgreSQL cluster), tracked as an explicit deployment risk in Section 10 of the architecture review.

## ADR-005: Tauri v2 (WebView2) + React/TypeScript Over Electron
- **Decision:** Target **Tauri v2** wrapping a React + TypeScript frontend for the Windows desktop shell, while allowing direct localhost React+Vite dev mode during Phase 1 before Rust/MSVC tooling is installed.
- **Justification:** Windows already includes Edge WebView2 (verified via registry check). Tauri consumes ~80–150 MB RAM vs Electron's 300–600+ MB, leaving crucial RAM headroom on a 16 GB machine for future local quantized LLMs and Pandas workloads, while offering native folder-picker dialogs and capability-restricted IPC.
- **Consequences:** `rustc`, `cargo`, and MSVC Build Tools are not currently installed on the dev workstation and must be added before Phase 3 desktop bundling. Backend and frontend remain decoupled from Tauri so Phase 1–2 development is not blocked.

## ADR-006: Argon2id + Opaque Server-Side Sessions with 30-Minute Inactivity Lock
- **Decision:** Hash passwords with Argon2id (`argon2-cffi`, 64 MiB memory cost, time cost 3, parallelism 4) and issue opaque 256-bit server-hashed session tokens in `HttpOnly; SameSite=Strict` cookies with CSRF headers and a 30-minute inactivity lock (`HTTP 423`).
- **Justification:** Stateful server sessions allow instant revocation on logout/role change and exact server-side enforcement of the 30-minute lock + password re-authentication requirement—something stateless JWTs cannot enforce reliably without server state anyway.
- **Consequences:** Requires a fast indexed DB lookup per authenticated request, negligible at local single-workstation concurrency.

## ADR-007: Strict Two-Role RBAC with Explicit Admin Case-Data Exclusion
- **Decision:** Implement exactly `IO` and `ADMIN` roles with deny-by-default authorization where `ADMIN` is explicitly blocked from all case, evidence, tool, chat, and report operations.
- **Justification:** Enforces separation of duties: administrators govern identity, audit integrity, and system configuration without being able to covertly browse sensitive criminal investigation files.
- **Consequences:** Admin troubleshooting uses opaque correlation IDs and non-sensitive audit metadata rather than viewing case contents.

## ADR-008: Read-Only Evidence Roots + Mandatory Pre-Tool SHA-256 Re-Verification
- **Decision:** Never copy/mutate original evidence in place; require manual IO root registration, strict `PathGuard` (blocking traversal, symlinks, and Windows NTFS junctions), read-only `'rb'` opens, and pre-processing SHA-256 verification before every tool run, writing generated artifacts to a separate directory.
- **Justification:** Preserves forensic chain-of-custody and guarantees any tampering on disk is detected before derived calculations or reports are produced.
- **Consequences:** Hashing large files adds proportional I/O time before parsing, mitigated by 1 MiB chunked streaming and cancellable background tasks.

## ADR-009: Provider-Neutral `ModelProvider` Boundary Treating Proposals as Untrusted
- **Decision:** Isolate future local model integration behind `ModelProvider` (`ModelRequest`, `ModelResponse`, `ToolProposal`, typed `ModelError`) with zero DB/FS/shell handles inside the adapter.
- **Justification:** Protects the system against prompt injection, model hallucinations, and vendor/runtime lock-in (allowing easy switching between GGUF/llama.cpp, ONNX, or future local runtimes).
- **Consequences:** Every model-suggested tool passes through the full Layer B/C authorization, schema, and IO confirmation pipeline.
