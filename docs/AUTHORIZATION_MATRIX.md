# Authorization Matrix (`app/security/authorization.py`)

CyberInvest AI enforces **deny-by-default** Role-Based Access Control (RBAC) through `AuthorizationService.authorize(session, actor, permission, case_id=None)` and the centralized `require_permission(...)` FastAPI dependency.

## Roles

- `IO`: Investigating Officer
- `ADMIN`: System Administrator

## Permission Matrix

| Permission | IO | ADMIN | Notes |
| :--- | :---: | :---: | :--- |
| `AUTH_SELF` | Allow | Allow | Login, session status, unlock, logout |
| `AUTH_CHANGE_PASSWORD` | Allow | Allow | Self-service password update |
| `IO_WORKSPACE` | Allow | **Deny (`403`)** | `/api/v1/io/dashboard` |
| `CASE_ACCESS` | Allow (501 until Phase 4) | **Deny (`403`)** | `/api/v1/io/cases` |
| `EVIDENCE_PROCESS` | Allow (501 until Phase 4) | **Deny (`403`)** | `/api/v1/io/evidence` |
| `INVESTIGATION_CHAT` | Allow (501 until Phase 5) | **Deny (`403`)** | `/api/v1/io/chat` |
| `REPORT_GENERATE` | Allow (501 until Phase 4) | **Deny (`403`)** | `/api/v1/io/reports` |
| `ACCOUNT_MANAGE` | **Deny (`403`)** | Allow | `/api/v1/admin/accounts/*` |
| `AUDIT_VIEW` | **Deny (`403`)** | Allow | `/api/v1/admin/audit/events` |
| `AUDIT_EXPORT` | **Deny (`403`)** | Allow | `/api/v1/admin/audit/export` |

## Anti-Escalation Rules

- Actor identity and role come exclusively from server-side `user_sessions JOIN users`.
- Request headers/bodies supplying roles cannot elevate privileges (`extra='forbid'` schemas reject unexpected fields).
- Every denied authorization check emits an `AUTHZ_DENIED` audit event.
- Hiding UI links is UX only; the backend enforces all boundaries.
