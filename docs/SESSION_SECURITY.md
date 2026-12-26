# Session Security & Inactivity Lock (`app/security/sessions.py`)

## Opaque Session Design

- **Token Generation:** 256-bit `secrets.token_urlsafe(32)` for both session token and per-session CSRF token.
- **Storage:** Server persists only `SHA-256` digests (`user_sessions.token_hash`, `user_sessions.csrf_token_hash`). Plaintext tokens are never logged or stored in DB.
- **Transport:** `HttpOnly`, `SameSite=Strict`, `Path=/api` cookie (`cyberinvest_session`) paired with `X-CSRF-Token` header held strictly in React process memory (never `localStorage`).
  - *Local Desktop Trade-off:* `CYBERINVEST_COOKIE_SECURE` defaults to `false` for local `http://127.0.0.1` development and should be set to `true` whenever HTTPS/TLS is enabled.

## Inactivity Lock & Expiration

- **Default Inactivity Lock:** `1800` seconds (30 minutes), configurable via `CYBERINVEST_SESSION_INACTIVITY_LOCK_SECONDS` (validated range `60..86400`; unchangeable by ordinary users).
- **Non-Extending Polling:** `GET /api/v1/auth/session` runs with `is_qualifying_activity=False` so automated UI polling never resets `last_activity_at`.
- **Lock Enforcement:** When inactivity reaches the threshold, the backend sets `is_locked = True`, records `SESSION_LOCKED`, and rejects protected API calls with `HTTP 423 SESSION_LOCKED`.
- **Password Unlock & Rotation:** `POST /api/v1/auth/unlock` requires password verification and rotates to a fresh session token while preserving the original `expires_at` absolute lifetime (`43200` seconds / 12 hours default).
- **Bulk Invalidation:** Account deactivation, role modification, password change, and Admin password reset immediately revoke all active sessions for the target user.
