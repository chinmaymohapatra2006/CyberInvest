"""Server-authoritative opaque session management and inactivity lock enforcement.

Purpose:
    Generates cryptographically random opaque session & CSRF tokens, hashes them
    with SHA-256 before persistence, enforces 30-minute inactivity locks and
    absolute expiration, and supports rotation and bulk invalidation.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.config import AppSettings
from app.database.auth_models import UserModel, UserSessionModel
from app.exceptions import AuthenticationAppError, SessionLockedAppError
from app.security.authorization import ActorContext, Role


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def hash_opaque_token(raw_token: str) -> str:
    """Derive deterministic SHA-256 digest of a high-entropy opaque token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class IssuedSession:
    """Returned to the HTTP layer only upon creation/rotation; never logged."""

    session_id: str
    raw_token: str
    raw_csrf_token: str
    issued_at: datetime
    expires_at: datetime


@dataclass(frozen=True)
class AuthenticatedSession:
    """Verified server-side actor and session metadata."""

    actor: ActorContext
    session_id: str
    is_locked: bool
    last_activity_at: datetime
    expires_at: datetime
    csrf_token_hash: str


class SessionService:
    """Manages opaque sessions, inactivity lock, rotation, and revocation."""

    def __init__(
        self,
        settings: AppSettings,
        audit_service: AuditService | None = None,
    ) -> None:
        self._inactivity_lock_seconds = settings.session_inactivity_lock_seconds
        self._absolute_lifetime_seconds = settings.session_absolute_lifetime_seconds
        self._audit = audit_service or AuditService()

    def create_session(
        self,
        session: Session,
        user: UserModel,
        *,
        previous_raw_token: str | None = None,
        reason: str = "LOGIN",
    ) -> IssuedSession:
        """Create a fresh opaque session, revoking any supplied prior token (fixation defense)."""
        if previous_raw_token:
            self.revoke_by_token(session, previous_raw_token, reason="SESSION_ROTATED")

        now = datetime.now(UTC)
        raw_token = secrets.token_urlsafe(32)
        raw_csrf = secrets.token_urlsafe(32)
        session_id = str(uuid.uuid4())
        expires_at = now + timedelta(seconds=self._absolute_lifetime_seconds)

        db_sess = UserSessionModel(
            id=session_id,
            user_id=user.id,
            token_hash=hash_opaque_token(raw_token),
            csrf_token_hash=hash_opaque_token(raw_csrf),
            is_locked=False,
            locked_at=None,
            created_at=now,
            last_activity_at=now,
            expires_at=expires_at,
            revoked_at=None,
            revocation_reason=None,
        )
        session.add(db_sess)
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="SESSION_CREATED",
                result="SUCCESS",
                actor_id=user.id,
                actor_role=user.role,
                target_user_id=user.id,
                metadata={"session_id": session_id, "reason": reason},
            ),
        )
        return IssuedSession(
            session_id=session_id,
            raw_token=raw_token,
            raw_csrf_token=raw_csrf,
            issued_at=now,
            expires_at=expires_at,
        )

    def authenticate_token(
        self,
        session: Session,
        raw_token: str | None,
        *,
        is_qualifying_activity: bool = True,
        allow_locked: bool = False,
        now_override: datetime | None = None,
    ) -> AuthenticatedSession:
        """Validate opaque session token, absolute expiry, active user, and inactivity lock."""
        if not raw_token:
            raise AuthenticationAppError(
                error_code="UNAUTHENTICATED",
                message="Authentication is required.",
            )

        now = now_override or datetime.now(UTC)
        token_digest = hash_opaque_token(raw_token)
        row = session.execute(
            select(UserSessionModel, UserModel)
            .join(UserModel, UserSessionModel.user_id == UserModel.id)
            .where(UserSessionModel.token_hash == token_digest)
        ).first()

        if row is None:
            raise AuthenticationAppError(
                error_code="SESSION_INVALID",
                message="Session is invalid or expired.",
            )

        db_sess, user = row
        if db_sess.revoked_at is not None:
            raise AuthenticationAppError(
                error_code="SESSION_INVALID",
                message="Session is invalid or expired.",
            )

        if not user.is_active:
            db_sess.revoked_at = now
            db_sess.revocation_reason = "ACCOUNT_INACTIVE"
            session.commit()
            raise AuthenticationAppError(
                error_code="ACCOUNT_INACTIVE",
                message="User account is inactive.",
            )

        if _as_utc(db_sess.expires_at) <= now:
            db_sess.revoked_at = now
            db_sess.revocation_reason = "ABSOLUTE_EXPIRATION"
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="SESSION_EXPIRED",
                    result="FAILURE",
                    actor_id=user.id,
                    actor_role=user.role,
                    target_user_id=user.id,
                    metadata={"session_id": db_sess.id},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="SESSION_EXPIRED",
                message="Session has expired. Please log in again.",
            )

        # Evaluate inactivity lock independently of background polling.
        inactivity_elapsed = (now - _as_utc(db_sess.last_activity_at)).total_seconds()
        if not db_sess.is_locked and inactivity_elapsed >= self._inactivity_lock_seconds:
            db_sess.is_locked = True
            db_sess.locked_at = now
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="SESSION_LOCKED",
                    result="SUCCESS",
                    actor_id=user.id,
                    actor_role=user.role,
                    target_user_id=user.id,
                    metadata={"session_id": db_sess.id, "reason": "INACTIVITY_TIMEOUT"},
                ),
            )
            session.commit()

        if db_sess.is_locked and not allow_locked:
            raise SessionLockedAppError()

        # Only qualifying user-initiated requests advance last_activity_at,
        # and absolute expiration (expires_at) is never extended.
        if is_qualifying_activity and not db_sess.is_locked:
            db_sess.last_activity_at = now
            session.flush()

        actor = ActorContext(
            user_id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=Role(user.role),
            session_id=db_sess.id,
            must_change_password=user.must_change_password,
        )
        return AuthenticatedSession(
            actor=actor,
            session_id=db_sess.id,
            is_locked=db_sess.is_locked,
            last_activity_at=_as_utc(db_sess.last_activity_at),
            expires_at=_as_utc(db_sess.expires_at),
            csrf_token_hash=db_sess.csrf_token_hash,
        )

    def validate_csrf(self, auth_session: AuthenticatedSession, raw_csrf: str | None) -> None:
        """Verify X-CSRF-Token matches server-stored per-session CSRF hash."""
        if not raw_csrf:
            raise AuthenticationAppError(
                error_code="CSRF_MISSING",
                message="CSRF validation failed.",
            )
        candidate_hash = hash_opaque_token(raw_csrf)
        if not hmac.compare_digest(candidate_hash, auth_session.csrf_token_hash):
            raise AuthenticationAppError(
                error_code="CSRF_INVALID",
                message="CSRF validation failed.",
            )

    def rotate_after_unlock(
        self,
        session: Session,
        old_session_id: str,
        user: UserModel,
    ) -> IssuedSession:
        """Unlock by issuing a rotated opaque session token and revoking the locked token."""
        now = datetime.now(UTC)
        old_sess = session.execute(
            select(UserSessionModel).where(UserSessionModel.id == old_session_id)
        ).scalar_one()
        remaining_expires = _as_utc(old_sess.expires_at)
        old_sess.revoked_at = now
        old_sess.revocation_reason = "UNLOCK_ROTATED"

        raw_token = secrets.token_urlsafe(32)
        raw_csrf = secrets.token_urlsafe(32)
        new_id = str(uuid.uuid4())
        new_sess = UserSessionModel(
            id=new_id,
            user_id=user.id,
            token_hash=hash_opaque_token(raw_token),
            csrf_token_hash=hash_opaque_token(raw_csrf),
            is_locked=False,
            locked_at=None,
            created_at=now,
            last_activity_at=now,
            expires_at=remaining_expires,
            revoked_at=None,
            revocation_reason=None,
        )
        session.add(new_sess)
        session.flush()
        self._audit.record(
            session,
            AuditEventInput(
                event_type="SESSION_UNLOCKED",
                result="SUCCESS",
                actor_id=user.id,
                actor_role=user.role,
                target_user_id=user.id,
                metadata={"old_session_id": old_session_id, "new_session_id": new_id},
            ),
        )
        return IssuedSession(
            session_id=new_id,
            raw_token=raw_token,
            raw_csrf_token=raw_csrf,
            issued_at=now,
            expires_at=remaining_expires,
        )

    def refresh_csrf_token(self, session: Session, session_id: str) -> str:
        """Rotate per-session CSRF secret without advancing inactivity activity timestamp."""
        raw_csrf = secrets.token_urlsafe(32)
        db_sess = session.execute(
            select(UserSessionModel).where(UserSessionModel.id == session_id)
        ).scalar_one()
        db_sess.csrf_token_hash = hash_opaque_token(raw_csrf)
        session.flush()
        return raw_csrf

    def revoke_by_token(
        self, session: Session, raw_token: str, *, reason: str = "LOGOUT"
    ) -> str | None:
        """Revoke a specific session token if active; return user_id if revoked."""
        token_digest = hash_opaque_token(raw_token)
        db_sess = session.execute(
            select(UserSessionModel).where(UserSessionModel.token_hash == token_digest)
        ).scalar_one_or_none()
        if db_sess is None or db_sess.revoked_at is not None:
            return None
        db_sess.revoked_at = datetime.now(UTC)
        db_sess.revocation_reason = reason
        session.flush()
        return db_sess.user_id

    def revoke_all_user_sessions(
        self,
        session: Session,
        user_id: str,
        *,
        reason: str,
        exclude_session_id: str | None = None,
    ) -> int:
        """Invalidate all active sessions belonging to a user."""
        now = datetime.now(UTC)
        stmt = (
            update(UserSessionModel)
            .where(
                UserSessionModel.user_id == user_id,
                UserSessionModel.revoked_at.is_(None),
            )
            .values(revoked_at=now, revocation_reason=reason)
        )
        if exclude_session_id:
            stmt = stmt.where(UserSessionModel.id != exclude_session_id)
        result = session.execute(stmt)
        session.flush()
        return int(result.rowcount or 0)
