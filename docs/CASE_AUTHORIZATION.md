# Case Authorization (`app/cases/authorization.py`)

## Rules

1. **Role Gate:** Every `/api/v1/cases/*` endpoint requires `Permission.CASE_ACCESS` via `AuthorizationService` (deny-by-default).
   - `IO`: Allowed to create cases and access cases where they hold an active `case_assignments` record.
   - `ADMIN`: Unconditionally denied with `HTTP 403 FORBIDDEN` (and logged as `AUTHZ_DENIED`).
2. **Case Assignment Gate:** `CaseAuthorizationService.authorize_case_access(session, actor, case_id)` joins `cases` with `case_assignments` requiring `user_id == actor.user_id` and `is_active == True`.
3. **Anti-IDOR Response Policy:** Malformed `case_id`, nonexistent `case_id`, and unauthorized `case_id` belonging to another IO all return identical `HTTP 404 CASE_NOT_FOUND` (`"Authorized case was not found."`), preventing existence enumeration. Cross-IO attempts against existing cases are logged internally as `CASE_ACCESS_DENIED` in `audit_events`.
4. **Protected Fields:** `CaseCreateRequest` and `CaseUpdateRequest` use `extra="forbid"` so client-supplied `id`, `created_by_id`, `assigned_io_id`, `status`, or timestamps are rejected (`422`).
