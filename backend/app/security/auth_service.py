"""Authentication orchestration service (login, logout, unlock, password change).

Purpose:
    Coordinates PasswordService, LoginAbuseProtectionService, SessionService, and
    AuditService without holding raw HTTP request/cookie concerns.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.config import AppSettings
from app.database.auth_models import UserModel
from app.exceptions import AuthenticationAppError
from app.security.abuse_protection import LoginAbuseProtectionService
from app.security.authorization import ActorContext, Role
from app.security.passwords import (
    PasswordService,
    normalize_username,
    validate_password_policy,
)
from app.security.sessions import IssuedSession, SessionService


@dataclass(frozen=True)
class LoginOutcome:
    """Result of a successful login or session unlock."""

    actor: ActorContext
    issued_session: IssuedSession


class AuthService:
    """High-level authentication workflows with anti-enumeration & audit logging."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        password_service: PasswordService | None = None,
        session_service: SessionService | None = None,
        abuse_service: LoginAbuseProtectionService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._passwords = password_service or PasswordService()
        self._audit = audit_service or AuditService()
        self._sessions = session_service or SessionService(settings, self._audit)
        self._abuse = abuse_service or LoginAbuseProtectionService(settings)

    def login(
        self,
        session: Session,
        *,
        username: str,
        password: str,
        source_key: str = "127.0.0.1",
        existing_cookie_token: str | None = None,
    ) -> LoginOutcome:
        """Authenticate username/password and issue a rotated opaque session."""
        try:
            self._abuse.check_and_increment_rate_limit(session, source_key)
        except Exception:
            session.commit()
            raise

        try:
            norm_username = normalize_username(username)
        except Exception:
            self._passwords.dummy_verify(password)
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="LOGIN_FAILED",
                    result="FAILURE",
                    actor_role="ANONYMOUS",
                    metadata={"reason": "INVALID_USERNAME_FORMAT"},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Invalid username or password.",
            ) from None

        user = session.execute(
            select(UserModel).where(UserModel.username == norm_username)
        ).scalar_one_or_none()

        # Unknown user: run dummy Argon2id check and return generic error (no enumeration).
        if user is None:
            self._passwords.dummy_verify(password)
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="LOGIN_FAILED",
                    result="FAILURE",
                    actor_role="ANONYMOUS",
                    attempted_username=norm_username,
                    metadata={"reason": "INVALID_CREDENTIALS"},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Invalid username or password.",
            )

        if not user.is_active:
            self._passwords.dummy_verify(password)
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="LOGIN_FAILED",
                    result="FAILURE",
                    actor_id=user.id,
                    actor_role=user.role,
                    attempted_username=norm_username,
                    target_user_id=user.id,
                    metadata={"reason": "ACCOUNT_INACTIVE"},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Invalid username or password.",
            )

        if self._abuse.is_account_locked(user):
            self._passwords.dummy_verify(password)
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="LOGIN_FAILED",
                    result="DENIED",
                    actor_id=user.id,
                    actor_role=user.role,
                    attempted_username=norm_username,
                    target_user_id=user.id,
                    metadata={"reason": "ACCOUNT_TEMP_LOCKED"},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Invalid username or password.",
            )

        if not self._passwords.verify_password(user.password_hash, password):
            triggered_lock = self._abuse.record_failed_attempt(session, user)
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="LOGIN_FAILED",
                    result="FAILURE",
                    actor_id=user.id,
                    actor_role=user.role,
                    attempted_username=norm_username,
                    target_user_id=user.id,
                    metadata={
                        "reason": "INVALID_CREDENTIALS",
                        "lockout_triggered": triggered_lock,
                    },
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Invalid username or password.",
            )

        # Success: clear failure counters, upgrade Argon2id hash if policy changed, issue session.
        self._abuse.reset_failures(session, user)
        if self._passwords.needs_rehash(user.password_hash):
            user.password_hash = self._passwords.hash_password(password)
            user.password_updated_at = datetime.now(UTC)

        issued = self._sessions.create_session(
            session,
            user,
            previous_raw_token=existing_cookie_token,
            reason="LOGIN",
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="LOGIN_SUCCESS",
                result="SUCCESS",
                actor_id=user.id,
                actor_role=user.role,
                target_user_id=user.id,
                metadata={"session_id": issued.session_id},
            ),
        )
        actor = ActorContext(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=Role(user.role),
            session_id=issued.session_id,
            must_change_password=user.must_change_password,
        )
        return LoginOutcome(actor=actor, issued_session=issued)

    def logout(self, session: Session, raw_token: str) -> None:
        """Invalidate current session and record logout audit event."""
        auth_sess = self._sessions.authenticate_token(
            session, raw_token, is_qualifying_activity=False, allow_locked=True
        )
        self._sessions.revoke_by_token(session, raw_token, reason="LOGOUT")
        self._audit.record(
            session,
            AuditEventInput(
                event_type="LOGOUT",
                result="SUCCESS",
                actor_id=auth_sess.actor.user_id,
                actor_role=auth_sess.actor.role.value,
                target_user_id=auth_sess.actor.user_id,
                metadata={"session_id": auth_sess.session_id},
            ),
        )

    def unlock(
        self,
        session: Session,
        *,
        raw_token: str,
        password: str,
        source_key: str = "127.0.0.1",
    ) -> LoginOutcome:
        """Re-authenticate password to unlock a locked session and rotate token."""
        try:
            self._abuse.check_and_increment_rate_limit(session, f"unlock:{source_key}")
        except Exception:
            session.commit()
            raise

        auth_sess = self._sessions.authenticate_token(
            session, raw_token, is_qualifying_activity=False, allow_locked=True
        )
        user = session.execute(
            select(UserModel).where(UserModel.id == auth_sess.actor.user_id)
        ).scalar_one()

        if self._abuse.is_account_locked(user) or not self._passwords.verify_password(
            user.password_hash, password
        ):
            self._abuse.record_failed_attempt(session, user)
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="SESSION_UNLOCK_FAILED",
                    result="FAILURE",
                    actor_id=user.id,
                    actor_role=user.role,
                    target_user_id=user.id,
                    metadata={"session_id": auth_sess.session_id},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Password verification failed.",
            )

        self._abuse.reset_failures(session, user)
        issued = self._sessions.rotate_after_unlock(session, auth_sess.session_id, user)
        actor = ActorContext(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=Role(user.role),
            session_id=issued.session_id,
            must_change_password=user.must_change_password,
        )
        return LoginOutcome(actor=actor, issued_session=issued)

    def change_own_password(
        self,
        session: Session,
        *,
        actor: ActorContext,
        current_password: str,
        new_password: str,
    ) -> IssuedSession:
        """Verify current password, apply policy, update hash, and rotate sessions."""
        user = session.execute(
            select(UserModel).where(UserModel.id == actor.user_id)
        ).scalar_one()
        if not self._passwords.verify_password(user.password_hash, current_password):
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="PASSWORD_CHANGE_FAILED",
                    result="FAILURE",
                    actor_id=user.id,
                    actor_role=user.role,
                    target_user_id=user.id,
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="INVALID_CREDENTIALS",
                message="Current password verification failed.",
            )

        validate_password_policy(new_password, user.username)
        if self._passwords.verify_password(user.password_hash, new_password):
            raise AuthenticationAppError(
                error_code="PASSWORD_REUSE_REJECTED",
                message="New password must differ from current password.",
            )

        user.password_hash = self._passwords.hash_password(new_password)
        user.must_change_password = False
        user.password_updated_at = datetime.now(UTC)
        session.flush()

        # Invalidate all existing sessions and issue a fresh rotated session for caller.
        revoked_count = self._sessions.revoke_all_user_sessions(
            session, user.id, reason="PASSWORD_CHANGED"
        )
        issued = self._sessions.create_session(session, user, reason="PASSWORD_CHANGED")
        self._audit.record(
            session,
            AuditEventInput(
                event_type="PASSWORD_CHANGED",
                result="SUCCESS",
                actor_id=user.id,
                actor_role=user.role,
                target_user_id=user.id,
                metadata={"revoked_sessions": revoked_count},
            ),
        )
        return issued
