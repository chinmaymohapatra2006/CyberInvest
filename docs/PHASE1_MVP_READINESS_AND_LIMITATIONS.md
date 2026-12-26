# CyberInvest AI — Phase 1 MVP Readiness, Limitations & Known Gaps

## 1. Current MVP Scope (Deterministic Agent First)

Phase 1 implements a complete **model-independent deterministic investigation workbench**:
authentication & session locking, backend RBAC (`IO` vs `ADMIN`), case isolation, read-only local evidence intake with SHA-256 verification, CSV/XLSX/XLS/PDF/TXT parsing, local offline Tesseract OCR, case-scoped deterministic agent chat (`27` approved tools), deterministic CDR/IPDR/CAF/Bank analysis & correlation, explainable guidance, versioned offline Indian legal reference lookup, and deterministic PDF/DOCX/TXT document generation.

**No real AI language model is integrated in Phase 1.** `ModelStatusService` returns `configured=false` (`UnconfiguredModelProvider`), and unsupported natural-language chat queries explicitly return `MODEL_UNAVAILABLE`.

## 2. Verified Environment & Test Scope Limitations

- **Database Backend Tested:** All automated unit, migration (`0001`–`0011`), security, and end-to-end tests in this Phase 1 workspace ran against **SQLite** because local Windows PostgreSQL service port `127.0.0.1:5432` was unreachable inside the isolated build/test environment (`connect_ex=10035`). While schemas and Alembic revisions are written for SQLAlchemy + PostgreSQL compatibility, live PostgreSQL 18 runtime execution, concurrency locking, and production backup/restore still require verification on the target host PostgreSQL instance.
- **Desktop Packaging (Tauri):** The frontend is built as a desktop-ready React + TypeScript + Vite SPA bundle (`tauri://localhost` CORS origin supported), and the backend runs locally on `127.0.0.1:8000`; native Tauri executable bundling (`src-tauri/` / Windows `.msi` installer) has **not** yet been added in Phase 1.
- **OCR Language Packs & Quality Boundaries:** Local Tesseract OCR (`C:\Program Files\Tesseract-OCR\tesseract.EXE` detected on host) supports `eng` out of the box when `eng.traineddata` is present; Tamil (`tam`) and mixed (`eng+tam`) OCR require explicit installation of `tam.traineddata` by the system administrator. Handwriting recognition, severely skewed scans, low-DPI photos, stamps obscuring text, and complex merged tables remain known OCR limitations requiring IO verification.
- **Legal Package Admin UI:** Verified legal package installation (`POST /api/v1/legal/packages/install`, signed payload verification, Admin-only RBAC) is implemented and tested at the API/service level; dedicated Admin frontend controls for importing updated legal JSON packages are not yet exposed in the Admin dashboard UI.
- **Security Posture Statement:** Security tests pass across password hashing (Argon2id), session lifetime/inactivity lock, CSRF, login rate limiting, anti-IDOR case checks, path/symlink/junction traversal prevention, tool registry validation, template sanitization, and append-only audit hash chaining. **No software is vulnerability-free**; before processing real law-enforcement evidence, the application must undergo independent security review, host-level OS hardening, PostgreSQL validation, and network-isolation verification.

## 3. Phase 2 Roadmap Dependencies

1. Live PostgreSQL 18 integration test pass and automated local backup runbooks.
2. Tauri desktop wrapper & native OS folder-picker IPC bridge.
3. Offline local pretrained language model evaluation/integration behind `app/models/provider.py` (`ModelProvider`) for Tamil/English natural-language query parsing and draft explanation — strictly constrained by `ModelProposalSecurityValidator` and backend RBAC.
