# Authentication Architecture (`app/security/`)

## Overview

CyberInvest AI implements local username-and-password authentication in `backend/app/security/` with zero external identity providers and no public registration.

## Modules

- `app/security/passwords.py`: Username normalization, password policy enforcement, and Argon2id hashing (`PasswordService`).
- `app/security/abuse_protection.py`: Fixed-window source rate limiting and progressive temporary account lockouts (`LoginAbuseProtectionService`).
- `app/security/auth_service.py`: Coordinates login, logout, unlock, and self-service password change (`AuthService`).

## Username & Password Policy

- **Username:** Normalized via `strip().lower()`, validated against `^[a-z0-9][a-z0-9._-]{2,63}$`, unique in PostgreSQL/SQLite (`users.username`).
- **Password:** Minimum 12 characters, maximum 256 characters (no silent truncation). Passwords under 20 characters require at least 3 of: lowercase, uppercase, digit, symbol. Passphrases of 20–256 characters require at least 2 character classes or 3+ words. Cannot contain the username.
- **Hashing:** Argon2id (`argon2-cffi`) with `time_cost=3`, `memory_cost=65536` (64 MiB), `parallelism=4`, `hash_len=32`, `salt_len=16`. Rehashes automatically on login if parameters change (`needs_rehash`).
- **Anti-Enumeration:** Unknown usernames, inactive accounts, locked accounts, and wrong passwords all execute an Argon2id verification (`dummy_verify` when user is missing/inactive/locked) and return the same generic `"Invalid username or password."` (`HTTP 401`).

## Abuse Protection & Limitations

- Per-source rate limiting (`auth_attempt_buckets`) defaults to 20 requests per 60-second window (`429 RATE_LIMITED`).
- Per-account progressive temporary lockout triggers at `login_max_failures` (default `5`), locking for `login_lockout_seconds * min(2**overage, 4)` (default 15–60 minutes, avoiding permanent DoS).
- **Limitation:** Rate limiting keys off `request.client.host`; on a local single-workstation deployment, all local clients share `127.0.0.1`.
