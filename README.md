# CyberInvest AI

CyberInvest AI is a local-first, offline-capable cybercrime investigation assistance workbench for authorized Investigating Officers (`IO`) and system Administrators (`ADMIN`).

## Current Implementation Stage (Phase 1 MVP)

Prompts 1 through 13 have been implemented and verified for the deterministic Phase 1 MVP:

- **Architecture & Security Foundation (Prompts 1–2):** Modular Python 3.13 + FastAPI backend, React + TypeScript + Vite frontend, strict loopback posture, environment configuration, and structured redacted logging.
- **Authentication, RBAC & Session Security (Prompt 3):** Argon2id password hashing, explicit Admin bootstrap (`bootstrap-admin` CLI or guarded one-time token), opaque server-side sessions, inactivity lock/unlock, login throttling, CSRF protection, and strict `IO` vs `ADMIN` separation.
- **Case Management & Isolation (Prompt 4):** Normalized case records, idempotent creation, optimistic locking, status transitions/reopening, and anti-IDOR backend isolation.
- **Evidence Folder Intake & Integrity (Prompt 5):** Explicit manual local folder assignment, path/symlink/junction escape rejection, read-only scanning, and baseline SHA-256 verification.
- **Evidence Parsing & Extraction (Prompt 6):** Deterministic CDR, IPDR, CAF, Bank, PDF-text, and plain-text parsing with IO-confirmed column mapping, row provenance, and rejected-row isolation.
- **Local Offline OCR (Prompt 7):** Local Tesseract page-by-page OCR (`eng`, `tam`, `eng+tam`), low-confidence flagging, IO review/correction versioning, and `"PROCESSED EXTRACT (OCR)"` labeling.
- **Investigation Chat & Agent Foundation (Prompt 8):** Case-isolated chat and deterministic tool controller (`27` registered tools) with a provider-neutral AI boundary (`UnconfiguredModelProvider`; **no real AI model is integrated yet**).
- **Deterministic Investigation Analysis & Correlation (Prompt 9):** Number profile, contact frequency, time activity, IMEI/IMSI, cell tower, IPDR, bank Decimal analysis, CDR-bank temporal correlation, IPDR correlation, and authorized cross-case matching.
- **Investigation Guidance (Prompt 10):** Case completeness assessment, deterministic gap detection, data-quality contradiction checks, prioritized recommendations, and structured Q&A.
- **Legal Reference System (Prompt 11):** Versioned, offline Indian legal provisions (BNS, BNSS, BSA, IT Act 2000, PMLA) with date applicability checks and signed/verified package support (`legal-in-cyber-v1.0.0`).
- **Document Generation (Prompt 12):** Deterministic DOCX/PDF investigation reports with mandatory disclaimer and SHA-256 provenance, plus TXT/DOCX official letters and email drafts stored outside evidence folders.
- **Integration, E2E & MVP Readiness (Prompt 13):** End-to-end synthetic workflow verification, 100,000-row CDR pipeline benchmark, security checks, and deployment/demonstration documentation.

**Still Pending Future Phases:** Desktop shell packaging (Tauri bundling) and Phase 2 local AI model selection, evaluation, and integration.

## Repository Layout

- `backend/` — Python 3.13 + FastAPI backend (`app/`, `alembic/`, `tests/`).
- `frontend/` — React + TypeScript + Vite web/desktop-ready interface (`src/`, `src/tests/`).
- `demo/synthetic_dataset/` — Clearly labeled synthetic CDR, Bank, CAF, and IPDR files for demonstrations and training.
- `docs/` — Installation, configuration, testing, walkthrough, and Phase 1 MVP readiness documentation.
- Root `*.md` — Approved architecture, threat model, database design, roadmap, and ADR blueprints.

## Quick Start

1. Read [docs/INSTALLATION_AND_SETUP.md](docs/INSTALLATION_AND_SETUP.md) for local PostgreSQL, Python, OCR (`tesseract`), frontend, and initial Admin bootstrap instructions.
2. Follow [docs/DEMONSTRATION_WALKTHROUGH.md](docs/DEMONSTRATION_WALKTHROUGH.md) using [demo/synthetic_dataset/README_SYNTHETIC.md](demo/synthetic_dataset/README_SYNTHETIC.md) to walk through the complete IO & Admin workflows.
3. Review [docs/PHASE1_MVP_READINESS_AND_LIMITATIONS.md](docs/PHASE1_MVP_READINESS_AND_LIMITATIONS.md) before any pilot deployment.
