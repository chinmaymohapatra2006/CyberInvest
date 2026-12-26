# CyberInvest AI — Project Overview

## 1. Purpose and Mission

**CyberInvest AI** is a locally operated, offline-capable desktop investigation assistance application designed for authorized **Investigating Officers (IOs)** handling cybercrime and digital financial/forensic cases. It enables officers to organize cases, register read-only evidence folders, verify cryptographic evidence integrity, execute deterministic parsing and correlation workflows, inspect structured findings with strict source provenance, and generate formal investigation documents.

CyberInvest AI is engineered around a strict two-pillar separation:

1. **Component A — AI Agent System (Deterministic Core, Built First):** A deterministic workflow orchestrator, task state machine, approved tool registry, and investigation pipeline that operates reliably with **zero dependency on any language model**.
2. **Component B — AI Model (Optional Future Layer, Built Later):** A locally hosted, provider-neutral language model boundary introduced in later phases strictly to assist with natural-language querying and structured tool proposals—never as an autonomous actor and never granted direct access to the filesystem, database, or OS shell.

---

## 2. Existing Repository & Development Environment Assessment

An inspection of the workspace (`c:\Users\chinm\Downloads\police`) and local Windows development host established the following baseline:

| Aspect | Observed State | Architectural Implication |
| :--- | :--- | :--- |
| **Workspace Contents** | Empty directory (no source files, no existing modules, no git repository initialized). | Clean greenfield repository layout can be established with strict module boundaries from day one. |
| **Operating System** | Windows development environment; Microsoft Edge WebView2 runtime registry entry present. | Desktop shell targeting WebView2 is natively supported at runtime without bundling Chromium. |
| **Python Runtime** | Python `3.13.12` installed with `fastapi 0.129.0`, `uvicorn 0.40.0`, `SQLAlchemy 2.0.46`, `alembic 1.18.4`, `pydantic 2.12.5`, `argon2-cffi 25.1.0`, `cryptography 46.0.5`, `pandas 2.3.3`, `PyMuPDF 1.27.2.3`, `pypdf 6.7.0`, `openpyxl 3.1.5`. | Backend and deterministic data-processing ecosystem is already available; dependencies must be explicitly pinned in a project lockfile. |
| **Node.js Runtime** | Node `v24.14.1` and `npm 11.11.0` installed. | Ready for React + TypeScript frontend build tooling. |
| **Rust / Cargo** | `rustc` and `cargo` are **not** currently installed. | Tauri v2 desktop packaging requires installing the Rust toolchain and MSVC Build Tools before building the native shell; Phase 1 backend/UI development can proceed independently over localhost. |
| **Database CLI** | `psql (PostgreSQL) 18.6` CLI is installed; Windows service status could not be queried under restricted sandbox permissions. | Local PostgreSQL 18 is viable for development, pending verification of the running local cluster and service configuration. |
| **Git** | `git 2.51.2.windows.1` installed. | Ready for repository initialization and commit hygiene. |
| **Existing Security/Code Issues** | None (no prior code exists); `pytest` and PostgreSQL Python drivers (`psycopg`) were not observed in the inspected pip package list and must be added to the project virtual environment. | All dependencies will be isolated inside a dedicated project `.venv` and pinned cleanly. |

---

## 3. Target Hardware & Operational Constraints

| Constraint | Specification | Design Response |
| :--- | :--- | :--- |
| **CPU** | Intel Core i5-13420H (hybrid P/E cores) | Bound CPU-heavy hashing/parsing workers (`max_workers` capped at 2–4) so UI and API remain responsive. |
| **Memory** | 16 GB RAM | Avoid memory-bloated Chromium shells (favor WebView2/Tauri over Electron), stream evidence hashing in 1 MiB chunks, process large tabular files in bounded chunks, and reserve 4–6 GB RAM headroom for a future quantized local LLM. |
| **Graphics** | Integrated graphics (no discrete VRAM) | Future local LLM (Phase 3) must target CPU / integrated-GPU-friendly quantized GGUF models (e.g., 3B–7B Q4_K_M) rather than large unquantized weights. |
| **Network Posture** | Offline-capable, local desktop only | Bind backend exclusively to `127.0.0.1`; disable outbound telemetry/cloud calls in core workflows; zero inbound LAN/WAN exposure by default. |

---

## 4. User Roles Summary

CyberInvest AI defines **exactly two primary user roles**, enforced server-side with deny-by-default authorization:

1. **Investigating Officer (`IO`):** Creates and manages assigned cases, registers read-only evidence folders, reviews inventories, triggers approved deterministic analysis tools, uses the future investigation assistant, and generates/reviews investigation documents. Cannot manage user accounts, roles, or system-wide administrative configuration.
2. **Administrator (`ADMIN`):** Creates and manages user accounts, assigns roles, inspects and exports tamper-evident audit logs, and manages approved application configuration/updates. **Strictly prohibited** from accessing case contents, evidence inventories, evidence files, analysis execution, investigation chat, or generated case reports.

---

## 5. Proposed Repository Structure (Target Layout)

No application code is implemented during Phase 0 (this blueprint). When Phase 1 begins, the repository will follow this modular layout:

```text
cyberinvest-ai/
├── PROJECT_OVERVIEW.md              # Architecture & foundation blueprints (root docs)
├── SYSTEM_ARCHITECTURE.md
├── SECURITY_ARCHITECTURE.md
├── MODULE_BOUNDARIES.md
├── DATABASE_DESIGN.md
├── AGENT_ARCHITECTURE.md
├── FUTURE_MODEL_INTEGRATION.md
├── DEVELOPMENT_ROADMAP.md
├── THREAT_MODEL.md
├── ARCHITECTURE_DECISIONS.md
├── pyproject.toml                   # Pinned Python backend dependencies & test config
├── requirements.lock                # Hash-pinned production dependencies
├── alembic.ini                      # Database migration configuration
├── backend/
│   ├── src/
│   │   └── cyberinvest/
│   │       ├── main.py              # FastAPI app factory & lifespan hooks
│   │       ├── config.py            # Validated local configuration & secret loading
│   │       ├── cli.py               # Admin bootstrap & audit verification CLI
│   │       ├── api/                 # Layer B HTTP routers & Pydantic request/response DTOs
│   │       ├── security/            # AuthN (Argon2id, sessions), AuthZ (RBAC), CSRF, lockouts
│   │       ├── audit/               # Append-only hash-chained audit writer & verifier
│   │       ├── cases/               # Case lifecycle & case-assignment isolation services
│   │       ├── evidence/            # Folder registration, read-only path guard, SHA-256 hashing
│   │       ├── agent/               # Layer C deterministic controller, task state machine, registry
│   │       ├── tools/               # Layer D deterministic investigation tools (Phase 2+)
│   │       ├── model_boundary/      # Layer F provider-neutral ModelProvider contracts (optional)
│   │       └── db/                  # SQLAlchemy models, repositories, Alembic migrations
│   └── tests/                       # Unit, security, isolation, and contract tests
├── frontend/
│   ├── package.json                 # Pinned React + TypeScript dependencies
│   ├── package-lock.json
│   └── src/
│       ├── api/                     # Typed HTTP client with CSRF & lock handling
│       ├── auth/                    # Login, 30-min lock screen, role routing
│       ├── io/                      # IO workspace (cases, evidence, tasks, documents)
│       └── admin/                   # Admin workspace (users, roles, audit viewer/export, config)
└── desktop/                         # Tauri v2 shell (Rust capability config & sidecar launcher)
    └── src-tauri/
```

---

## 6. Core Non-Negotiables

- **No LLM required in Phase 1:** Every investigation workflow must succeed deterministically without a model.
- **Original evidence is immutable:** Read-only access only; SHA-256 verified before every processing run.
- **Strict case isolation:** No cross-case queries, task sharing, or model context bleed.
- **No unnecessary complexity:** No multi-agent swarms, LangChain/AutoGen frameworks, microservices, or fake AI stubs pretending to be real intelligence.
- **Honest security posture:** Layered controls reduce risk significantly but do not guarantee zero vulnerabilities; residual risks are explicitly tracked in [THREAT_MODEL.md](file:///c:/Users/chinm/Downloads/police/THREAT_MODEL.md).
