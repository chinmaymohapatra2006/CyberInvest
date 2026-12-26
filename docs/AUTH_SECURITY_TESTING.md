# Authentication & Security Testing Guide

## Backend Security Suites (`backend/tests/`)

Run all backend tests and linting from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\ruff.exe check app tests
```

### Security Test Coverage

- `test_auth_passwords_bootstrap.py`: Username normalization, password policy bounds (12–256 chars, passphrase support, no silent truncation), Argon2id verification & malformed hash handling, HTTP bootstrap token validation, repeat rejection, and 4-thread concurrent bootstrap race test.
- `test_auth_sessions_lock.py`: `HttpOnly`/`SameSite=Strict` cookie flags, login session rotation, CSRF enforcement, logout invalidation, non-extending `/auth/session` polling, 30-min inactivity lock (`423`), unlock failure/success + token rotation, and non-extendable absolute session expiration.
- `test_authz_rbac.py`: Unauthenticated denials (`401`), `ADMIN` vs `IO` strict matrix (`ADMIN` gets `403` on `/io/*`; `IO` gets `403` on `/admin/*`), forged role headers/bodies rejected.
- `test_abuse_and_accounts.py`: Enumeration-resistant generic `401` errors, temporary lockout on repeated failures, rate limiting (`429`), Admin recovery, self/last-Admin deactivation and role-change protection, session invalidation on password reset and deactivation, hash-chained audit verification, and absence of secrets in audit payloads.

## Frontend Auth & RBAC Suites (`frontend/src/tests/`)

Run from `frontend/`:

```powershell
npm test
npm run lint
npm run build
```

Covers unauthenticated login screen, show/hide password toggle, generic error display, absence of `localStorage` tokens, `IO` vs `ADMIN` role routing, and `SessionLockScreen` hiding protected UI until password unlock.
