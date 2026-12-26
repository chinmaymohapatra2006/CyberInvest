# Account Management (`app/accounts/service.py`)

All account-management endpoints under `/api/v1/admin/accounts` require an active, unlocked `ADMIN` session (`Permission.ACCOUNT_MANAGE`). `IO` accounts receive `403 FORBIDDEN`.

## Supported Operations

- `POST /api/v1/admin/accounts`: Create `IO` or `ADMIN` accounts (enforces username & password policy; defaults `require_password_change=true`).
- `GET /api/v1/admin/accounts`: List or search (`search`, `role`, `is_active`) without returning `password_hash` or session tokens.
- `GET /api/v1/admin/accounts/{user_id}`: View account status and audit modification history.
- `POST /api/v1/admin/accounts/{user_id}/deactivate`: Requires Admin password re-authentication (`reauth_password`), revokes all active target sessions, and blocks self-deactivation or deactivating the last active `ADMIN`.
- `POST /api/v1/admin/accounts/{user_id}/reactivate`: Restores account access and clears temporary login lockouts.
- `POST /api/v1/admin/accounts/{user_id}/role`: Requires Admin password re-authentication, blocks self-role-change and demoting the last active `ADMIN`, and revokes all active target sessions.
- `POST /api/v1/admin/accounts/{user_id}/reset-password`: Local temporary password reset (documented in [PASSWORD_RECOVERY.md](PASSWORD_RECOVERY.md)).
