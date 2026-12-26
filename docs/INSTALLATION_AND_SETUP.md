# CyberInvest AI — Phase 1 MVP Installation & Setup Guide

This guide covers clean local setup for Windows 11 workstations (tested on Windows 11, Python 3.13.12, local CPU execution). No cloud service or external AI API key is required.

## 1. Prerequisites

- **Python:** `3.13.x` (`pyproject.toml` requires `>=3.13,<3.14`).
- **Node.js & npm:** Node.js LTS (for React + TypeScript + Vite frontend).
- **Local Database:** PostgreSQL 18 (recommended for local production deployment, bound strictly to `127.0.0.1:5432`) or SQLite (supported for automated tests / evaluation).
- **Local Offline OCR (optional if scanning PDFs/images):**
  - [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) installed locally (e.g., `C:\Program Files\Tesseract-OCR\tesseract.EXE`).
  - Language data packs (`eng.traineddata` for English; `tam.traineddata` for Tamil when Tamil/mixed OCR is required). Missing language packs are detected automatically and reported without auto-downloading.

## 2. Environment Configuration

1. Copy `.env.example` to `.env` in the repository root (`.env` is gitignored):
   - Set `CYBERINVEST_APP_SECRET` to a locally generated 64+ character random secret.
   - Set `CYBERINVEST_HOST=127.0.0.1` and `CYBERINVEST_PORT=8000` (must remain loopback-only).
   - Set `CYBERINVEST_DB_HOST=127.0.0.1`, `CYBERINVEST_DB_PORT=5432`, `CYBERINVEST_DB_NAME`, `CYBERINVEST_DB_USER`, and `CYBERINVEST_DB_PASSWORD` (or `CYBERINVEST_DATABASE_URL` for local SQLite testing).
   - Set `CYBERINVEST_DOCUMENTS_OUTPUT_DIR` to a dedicated local folder **outside** any evidence folder (default: `./generated_documents`).
   - Optionally set `CYBERINVEST_OCR_TESSERACT_CMD` / `CYBERINVEST_OCR_TESSDATA_DIR` if Tesseract is not on `PATH`.

## 3. Backend Setup & Database Migrations

From `backend\`:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\alembic.exe upgrade head
```

### Initial Administrator Bootstrap (First Run)

Never use default credentials. Create the single initial `ADMIN` account using the CLI:

```powershell
.\.venv\Scripts\python.exe -m app.cli bootstrap-admin --username chief_admin --display-name "System Administrator"
```

After creation, bootstrap is permanently locked (`BOOTSTRAP_ALREADY_COMPLETED`). Use the Admin UI or CLI workflows to create separate `IO` (Investigating Officer) accounts.

## 4. Frontend Setup

From `frontend\`:

```powershell
npm install
npm run build
```

## 5. Starting the Local Application

- **Backend (loopback only):**
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
  ```
- **Frontend (development server, loopback only):**
  ```powershell
  cd frontend
  npm run dev -- --host 127.0.0.1 --port 5173
  ```

## 6. Verification Commands

- Backend lint: `backend\.venv\Scripts\ruff.exe check backend\app backend\tests`
- Backend tests: `backend\.venv\Scripts\pytest.exe backend\tests -v`
- Frontend tests, typecheck & build: `cd frontend; npm test; npm run lint; npm run build`

## 7. Backup & Evidence Safety Recommendations

- Back up the local PostgreSQL database (`pg_dump`) and `CYBERINVEST_DOCUMENTS_OUTPUT_DIR` to encrypted local offline media on a scheduled basis.
- Never store generated documents or temporary OCR workspaces inside an original evidence folder.
- Audit records (`audit_events`) are append-only with a SHA-256 hash chain; Admins may export audit logs from the Admin Audit UI (`GET /api/v1/admin/audit/export`) for archival verification.
