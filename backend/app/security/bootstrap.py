"""Secure first-run Administrator bootstrap service.

Purpose:
    Creates the single initial ADMIN account via explicit CLI or protected local
    setup token, enforcing concurrency safety and permanent one-time completion.
"""

from __future__ import annotations

import hmac
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.config import AppSettings
from app.database.auth_models import SystemBootstrapStateModel, UserModel
from app.exceptions import AuthorizationAppError, ConflictAppError
from app.security.authorization import Role
from app.security.passwords import (
    PasswordService,
    normalize_username,
    validate_password_policy,
)


@dataclass(frozen=True)
class BootstrapResult:
    """Safe summary of completed initial Admin bootstrap."""

    admin_user_id: str
    username: str
    display_name: str
    completed_at: datetime


class BootstrapService:
    """Handles concurrency-safe, one-time initial Admin provisioning."""

    def __init__(
        self,
        settings: AppSettings,
        password_service: PasswordService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._settings = settings
        self._passwords = password_service or PasswordService()
        self._audit = audit_service or AuditService()

    def is_bootstrap_required(self, session: Session) -> bool:
        """Return True only if bootstrap has not completed and zero ADMIN accounts exist."""
        state = session.execute(
            select(SystemBootstrapStateModel).where(SystemBootstrapStateModel.id == 1)
        ).scalar_one_or_none()
        if state is not None and state.bootstrap_completed:
            return False
        admin_count = session.execute(
            select(func.count(UserModel.id)).where(UserModel.role == Role.ADMIN.value)
        ).scalar_one()
        return int(admin_count) == 0

    def verify_http_bootstrap_token(self, candidate_token: str | None) -> None:
        """Require explicit configured CYBERINVEST_BOOTSTRAP_TOKEN for HTTP bootstrap."""
        configured = (
            self._settings.bootstrap_token.get_secret_value().strip()
            if self._settings.bootstrap_token is not None
            else ""
        )
        if len(configured) < 24 or "REPLACE_WITH" in configured.upper():
            raise AuthorizationAppError(
                error_code="BOOTSTRAP_HTTP_DISABLED",
                message="HTTP bootstrap is disabled. Use the local CLI bootstrap command.",
            )
        if not candidate_token or not hmac.compare_digest(candidate_token, configured):
            raise AuthorizationAppError(
                error_code="BOOTSTRAP_TOKEN_INVALID",
                message="Invalid bootstrap setup token.",
            )

    def bootstrap_initial_admin(
        self,
        session: Session,
        *,
        username: str,
        display_name: str,
        password: str,
        channel: str = "CLI",
    ) -> BootstrapResult:
        """Atomically create the initial ADMIN account and lock bootstrap permanently."""
        norm_username = normalize_username(username)
        cleaned_display = display_name.strip()
        if len(cleaned_display) < 2 or len(cleaned_display) > 128:
            raise ConflictAppError(
                "INVALID_DISPLAY_NAME",
                "Display name must be between 2 and 128 characters.",
            )
        validate_password_policy(password, norm_username)

        if not self.is_bootstrap_required(session):
            raise ConflictAppError(
                error_code="BOOTSTRAP_ALREADY_COMPLETED",
                message="Initial administrator bootstrap has already been completed.",
            )

        now = datetime.now(UTC)
        admin_id = str(uuid.uuid4())
        user = UserModel(
            id=admin_id,
            username=norm_username,
            display_name=cleaned_display,
            password_hash=self._passwords.hash_password(password),
            role=Role.ADMIN.value,
            is_active=True,
            must_change_password=False,
            failed_login_count=0,
            locked_until=None,
            password_updated_at=now,
            created_by=None,
            created_at=now,
            updated_at=now,
        )
        session.add(user)
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictAppError(
                error_code="BOOTSTRAP_CONFLICT",
                message="Concurrent bootstrap or duplicate username detected.",
            ) from exc

        # Claim singleton row id=1 atomically so concurrent callers fail safely.
        existing_state = session.execute(
            select(SystemBootstrapStateModel).where(SystemBootstrapStateModel.id == 1)
        ).scalar_one_or_none()
        if existing_state is not None:
            if existing_state.bootstrap_completed:
                session.rollback()
                raise ConflictAppError(
                    error_code="BOOTSTRAP_ALREADY_COMPLETED",
                    message="Initial administrator bootstrap has already been completed.",
                )
            existing_state.bootstrap_completed = True
            existing_state.completed_at = now
            existing_state.bootstrapped_user_id = admin_id
        else:
            session.add(
                SystemBootstrapStateModel(
                    id=1,
                    bootstrap_completed=True,
                    completed_at=now,
                    bootstrapped_user_id=admin_id,
                )
            )
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictAppError(
                error_code="BOOTSTRAP_ALREADY_COMPLETED",
                message="Initial administrator bootstrap has already been completed.",
            ) from exc

        self._audit.record(
            session,
            AuditEventInput(
                event_type="ADMIN_BOOTSTRAPPED",
                result="SUCCESS",
                actor_id=admin_id,
                actor_role=Role.ADMIN.value,
                target_user_id=admin_id,
                metadata={"channel": channel, "username": norm_username},
            ),
        )
        return BootstrapResult(
            admin_user_id=admin_id,
            username=norm_username,
            display_name=cleaned_display,
            completed_at=now,
        )
