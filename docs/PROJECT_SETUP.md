# Project Setup Guide (Clean Windows Environment)

## Prerequisites

- **Python:** `3.13.x`
- **Node.js & npm:** `Node v24+` / `npm 11+`
- **PostgreSQL:** Local `PostgreSQL 18.x` (optional during pure unit tests; required for full DB readiness)

## 1. Environment Configuration

Copy the safe template to `.env` in the repository root and replace placeholder values locally:

```powershell
Copy-Item .env.example .env
```

Never commit `.env` to Git.

## 2. Backend Setup

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Run the backend API server on loopback:

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify health endpoint:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

## 3. Frontend Setup

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in a local browser.
