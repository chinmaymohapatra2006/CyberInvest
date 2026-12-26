# Secure Administrator Bootstrap (`app/security/bootstrap.py`)

CyberInvest AI ships with **no** default `admin/admin` account and **no** public signup endpoint.

## Option A — Recommended Local CLI Bootstrap

From `backend/` (with `.venv` activated and `.env` database configured):

```powershell
.\.venv\Scripts\python.exe -m app.cli bootstrap-admin --username chief_admin --display-name "Chief Administrator"
```

The CLI prompts securely without echoing the password, enforces the password policy, creates the single initial `ADMIN` user, and sets `system_bootstrap_state.bootstrap_completed = true` inside an atomic database transaction.

## Option B — Protected Local HTTP Bootstrap (Optional)

HTTP bootstrap (`POST /api/v1/auth/bootstrap`) is **disabled by default** (`403 BOOTSTRAP_HTTP_DISABLED`). To enable it temporarily for automated local provisioning:

1. Set a high-entropy (>=24 char, non-placeholder) `CYBERINVEST_BOOTSTRAP_TOKEN` in `.env`.
2. Submit `setup_token`, `username`, `display_name`, and `password` to `POST /api/v1/auth/bootstrap`.
3. Remove `CYBERINVEST_BOOTSTRAP_TOKEN` from `.env` afterward.

## Concurrency & One-Time Enforcement

- `system_bootstrap_state` enforces `CHECK (id = 1)` as a singleton guard. Concurrent bootstrap requests fail with `409 Conflict` / integrity rejection so at most one initial Administrator can ever be created.
- Subsequent calls fail permanently with `BOOTSTRAP_ALREADY_COMPLETED`.
