# CyberInvest AI — System Architecture

## 1. Architectural Style and Technology Stack

CyberInvest AI uses a **modular monolith backend + local desktop WebView shell + local relational database** architecture. This avoids unnecessary microservice IPC overhead while preserving strict internal module boundaries and low memory usage on a 16 GB RAM Windows workstation.

| Layer | Selected Technology | Justification |
| :--- | :--- | :--- |
| **Layer A — Desktop UI** | **Tauri v2** (Windows WebView2) + **React + TypeScript + Vite** | Reuses OS-native WebView2 (~80–150 MB RAM vs Electron's 300–600+ MB), provides native OS folder-picker dialogs for IO evidence root selection, enforces capability-based IPC, and bundles cleanly with a local FastAPI sidecar. |
| **Layer B — Backend Services** | **Python 3.13 + FastAPI + Uvicorn + Pydantic v2** | Matches target Python/Pandas data-processing ecosystem, enforces strict input/output schema validation, and binds strictly to `127.0.0.1` on a loopback port. |
| **Layer C — AI Agent System** | **Custom Deterministic Python State Machine** | Explicit `AgentController`, `WorkflowOrchestrator`, `TaskManager`, and `ToolRegistry`. Zero generic agent framework bloat; full pause/resume/cancel control. |
| **Layer D — Deterministic Tools** | **Python + hashlib + Pandas + PyMuPDF/pypdf + openpyxl + python-docx** | Pure deterministic algorithms for inventory, SHA-256 hashing, parsing, normalization, correlation, and structured reporting (implemented in Phase 2). |
| **Layer E — Data & Storage** | **Local PostgreSQL 18 (127.0.0.1 only) + SQLAlchemy 2.0 + Alembic + Local Case Output Store** | Enforces DB-level least-privilege roles (preventing `UPDATE`/`DELETE` on `audit_logs`), true concurrent read/write safety during background tasks, strict `CHECK`/FK constraints, and `JSONB` indexing. |
| **Layer F — Future Model Boundary** | **Provider-Neutral Python Protocol (`ModelProvider`)** | Isolated contract package (`model_boundary`) loaded only when explicitly enabled in Phase 3+; zero SDK bleed into business logic. |

---

## 2. Six-Layer Logical Architecture

```mermaid
flowchart TB
    subgraph LayerA["Layer A — Desktop UI (Tauri v2 + React/TS)"]
        UI_Auth["Login & 30-min Lock Screen"]
        UI_IO["IO Workspace (Cases, Evidence, Tasks, Docs)"]
        UI_Admin["Admin Console (Users, Roles, Audit, Config)"]
    end

    subgraph LayerB["Layer B — Backend Application Services (FastAPI, 127.0.0.1)"]
        API["REST/SSE API Routers + Pydantic DTOs"]
        AuthN["AuthN & Session Manager (Argon2id)"]
        AuthZ["Deny-by-Default Policy Engine (RBAC + Case Isolation)"]
        CaseSvc["Case Service"]
        EvidSvc["Evidence Service"]
        AuditSvc["Tamper-Evident Audit Service"]
    end

    subgraph LayerC["Layer C — AI Agent System (Deterministic Core)"]
        Ctrl["Agent Controller"]
        Orch["Workflow Orchestrator"]
        TaskMgr["Task Manager (Pause/Resume/Cancel)"]
        Reg["Approved Tool Registry"]
    end

    subgraph LayerD["Layer D — Deterministic Investigation Tools"]
        T_Inv["File Inventory & SHA-256 Verifier"]
        T_Parse["Structured Parsers (CSV/XLSX/PDF/Logs)"]
        T_Norm["Data Normalizer & Provenance Tagger"]
        T_Corr["Deterministic Correlation & Calculations"]
        T_Doc["Structured Document Generator"]
    end

    subgraph LayerE["Layer E — Data & Storage"]
        PG["Local PostgreSQL 18 (127.0.0.1)"]
        EvidFS["IO-Selected Evidence Folders (Read-Only Access)"]
        OutFS["Generated Case Artifacts Store (Separate Dir)"]
    end

    subgraph LayerF["Layer F — Future Model Boundary (Optional, Phase 3+)"]
        MP["ModelProvider Protocol"]
        LocalLLM["Local Pretrained Model Adapter"]
    end

    LayerA -->|"HTTPS/HTTP Loopback + Session Cookie + CSRF"| API
    API --> AuthN
    API --> AuthZ
    AuthZ --> CaseSvc
    AuthZ --> EvidSvc
    AuthZ --> Ctrl
    CaseSvc --> AuditSvc
    EvidSvc --> AuditSvc
    Ctrl --> AuditSvc
    Ctrl --> Orch
    Orch --> TaskMgr
    Orch --> Reg
    Reg --> LayerD
    Ctrl -.->|"Optional Phase 3+ Tool Proposals Only"| MP
    MP -.-> LocalLLM
    CaseSvc --> PG
    EvidSvc --> PG
    TaskMgr --> PG
    AuditSvc --> PG
    EvidSvc -->|"Read-Only"| EvidFS
    T_Inv -->|"Read-Only"| EvidFS
    T_Parse -->|"Read-Only"| EvidFS
    T_Doc -->|"Write Isolated Outputs"| OutFS
```

---

## 3. Runtime & Process Topology (Windows Desktop)

1. **Desktop Process (Tauri v2 / WebView2):**
   - Renders the React UI.
   - Connects **only** to `http://127.0.0.1:<port>` (strict CSP `connect-src 'self' http://127.0.0.1:<port>`).
   - Uses Tauri's native dialog capability (`dialog:allow-open` directory mode) so an IO can pick a local evidence folder and pass its path to the backend; Tauri grants **no** direct frontend `fs:read-all` or shell capabilities.
2. **Backend Process (FastAPI + Uvicorn Sidecar):**
   - Launched on localhost with a per-install/per-session startup secret or OS-authenticated local DB credentials.
   - Runs a bounded `ThreadPoolExecutor` / `ProcessPoolExecutor` (max 2–4 workers) for deterministic I/O and CPU tasks (SHA-256 hashing, Pandas parsing) so HTTP endpoints remain non-blocking.
   - Uses Server-Sent Events (SSE) or authenticated polling over loopback for live task progress updates (pause/resume/cancel status).
3. **Database Process (Local PostgreSQL 18):**
   - Configured with `listen_addresses = '127.0.0.1'` and `pg_hba.conf` restricted to local loopback `scram-sha-256` authentication.
   - Separate database roles for migrations (`cyberinvest_migrator`) vs runtime application execution (`cyberinvest_app`).

---

## 4. Key Architectural Invariants

1. **UI is Untrusted:** Every permission, role, case ownership, and argument constraint is re-verified inside Layer B before any Layer C/D/E call executes.
2. **No Backend Bypass by Agent:** `AgentController` receives an authenticated, authorized `ExecutionContext` constructed by Layer B—it never elevates privileges or accepts raw user/role IDs from untrusted payloads.
3. **Strict Evidence Separation:** Original IO-selected folders are opened read-only. Normalized intermediates and generated DOCX/PDF/JSON investigation reports live in `%LOCALAPPDATA%\CyberInvestAI\cases\<case_id>\outputs\` (or configured dedicated workspace data directory), never inside the source evidence folder.
4. **Strict Case Boundary:** Every database table holding case-scoped records carries `case_id` (`NOT NULL`, indexed, foreign-keyed to `cases`), and repository queries require `case_id` + authorized `actor_id`.
5. **Model Optionality:** Disabling or removing `model_boundary` leaves 100% of Phase 1–2 case management, evidence integrity verification, deterministic tool execution, and report generation functional.

---

## 5. Failure & Recovery Design

- **Backend Crash During Task:** Task steps persist checkpoints in PostgreSQL (`task_steps`). On restart, any `RUNNING` task from a prior PID is safely marked `INTERRUPTED` (resumable from last verified step after re-hashing source evidence).
- **Evidence Modification Mid-Investigation:** Before every parsing or analysis step, the file's SHA-256 is recomputed and compared to `initial_sha256`. On mismatch, execution halts immediately for that file, marks `INTEGRITY_MISMATCH`, and writes a critical audit record.
- **Database Unavailable:** Backend fails closed (refuses login, refuses evidence operations, surfaces clear health status to UI) rather than falling back to insecure file storage.
