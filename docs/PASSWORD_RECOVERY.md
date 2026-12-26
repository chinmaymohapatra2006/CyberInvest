# Local Password Recovery (`app/accounts/service.py`)

Because CyberInvest AI operates offline without email or cloud identity providers, password recovery uses an **Administrator-controlled local reset workflow**.

## Reset Procedure

1. An authenticated `ADMIN` navigates to **Account Management** -> **Manage** for the target user (or calls `POST /api/v1/admin/accounts/{user_id}/reset-password`).
2. The `ADMIN` enters a policy-compliant temporary password and re-authenticates with their own Admin password (`reauth_password`).
3. The backend:
   - Updates the user's Argon2id `password_hash`.
   - Sets `must_change_password = true`.
   - Clears temporary login lockouts (`failed_login_count = 0`, `locked_until = NULL`).
   - Immediately invalidates all active sessions for the target user (`ADMIN_PASSWORD_RESET`).
   - Records a `PASSWORD_RESET` audit event without logging or storing the temporary password.
4. The `ADMIN` delivers the temporary password out-of-band to the officer, who signs in and updates it via `/api/v1/auth/change-password`.

## Offline Recovery Limitations

- **Final Administrator Lockout:** If the sole `ADMIN` forgets their password and no second `ADMIN` exists, self-service email recovery is unavailable. Recovery requires authorized local database/CLI maintenance access on the host workstation. As an operational safeguard, agencies may provision a second backup `ADMIN` account stored in offline custody.
