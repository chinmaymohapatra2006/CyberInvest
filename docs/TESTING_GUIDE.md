# Testing Guide

## Backend Tests (`pytest`) & Lint (`ruff`)

From `backend/` (with `.venv` activated):

```powershell
pytest
ruff check app tests
```

Test suites cover:
- `tests/test_app_init.py` — App initialization, no premature business routes, production docs disabled, defensive security headers.
- `tests/test_config.py` — Environment overrides, loopback enforcement, wildcard CORS rejection, production secret enforcement.
- `tests/test_health.py` — Liveness vs readiness separation, `503` on `/health/ready` when degraded, zero DSN/password leakage.
- `tests/test_error_handling.py` — Standardized `ErrorResponse`, suppression of stack traces and internal exception strings.
- `tests/test_database.py` — Parameterized query execution, disabled DB status, Alembic `upgrade head` and `downgrade base`.
- `tests/test_logging_redaction.py` — Redaction of URL credentials, Bearer tokens, passwords, and evidence/case keys.
- `tests/test_boundaries.py` — Layer C (`agent`) and Layer F (`models`) instantiation without LLM SDKs.

## Frontend Tests (`vitest`) & Type Check (`tsc`)

From `frontend/`:

```powershell
npm test
npm run lint
npm run build
```
