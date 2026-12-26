# Security Notes (Foundation Stage)

## Controls Implemented in Foundation

1. **Loopback-Only Binding:** `AppSettings` rejects non-loopback `host` and `db_host` values (e.g., `0.0.0.0`).
2. **Restricted CORS:** Wildcard `*` and non-local origins are rejected at startup.
3. **Secret Hygiene:** `.env` is excluded via `.gitignore`; `.env.example` contains placeholders only; `SecretStr` prevents accidental serialization; `SensitiveDataFilter` redacts passwords, URL credentials, Bearer tokens, and evidence/case keys from operational logs.
4. **Safe Error Responses:** Unhandled exceptions return `INTERNAL_SERVER_ERROR` + `correlation_id` without stack traces, paths, or DB strings.
5. **Defensive HTTP Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`.
6. **Frontend Boundary:** No `localStorage` token storage; no direct DB access; runtime schema validation on API responses.

## Explicit Non-Claims & Deferred Security Controls

- These foundation controls **do not guarantee zero vulnerabilities**.
- Authentication (Argon2id, session cookies, 30-min lock), RBAC (`IO` vs `ADMIN`), CSRF validation, `PathGuard` (symlink/junction checks), and tamper-evident `audit_logs` are **not yet implemented** and remain tracked for their dedicated phases.
- Running the local dev server over `http://127.0.0.1` lacks transport TLS on loopback (mitigated by loopback isolation and Tauri WebView2 packaging in later phases).
