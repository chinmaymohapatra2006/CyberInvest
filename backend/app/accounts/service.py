"""Admin-only account-management and local password-reset workflows.

Purpose:
    Allows an authenticated ADMIN (never an IO) to create accounts, search/list
    accounts, deactivate/reactivate accounts, manage roles, and perform local
    temporary password resets while enforcing last-Admin safeguards and
    re-authentication for high-risk actions.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditRecordView, AuditService
from app.config import AppSettings
from app.database.auth_models import UserModel
from app.exceptions import (
    AuthenticationAppError,
    ConflictAppError,
    ValidationAppError,
)
from app.security import (
    ActorContext,
    AuthorizationService,
    PasswordService,
    Permission,
    Role,
    SessionService,
    normalize_username,
    validate_password_policy,
)


@dataclass(frozen=True)
class AccountSummaryView:
    """Safe user summary excluding password hashes and session secrets."""

    id: str
    username: str
    display_name: str
    role: Role
    is_active: bool
    must_change_password: bool
    failed_login_count: int
    locked_until: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AccountDetailView:
    """Account summary paired with recent account audit history."""

    account: AccountSummaryView
    history: list[AuditRecordView]


class AccountManagementService:
    """Business logic for Admin account provisioning, lifecycle, and resets."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        password_service: PasswordService | None = None,
        session_service: SessionService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._passwords = password_service or PasswordService()
        self._audit = audit_service or AuditService()
        self._sessions = session_service or SessionService(settings, self._audit)
        self._authz = authz_service or AuthorizationService(self._audit)

    def create_account(
        self,
        session: Session,
        actor: ActorContext,
        *,
        username: str,
        display_name: str,
        password: str,
        role: Role,
        require_password_change: bool = True,
    ) -> AccountSummaryView:
        """Create an IO or ADMIN account (ADMIN only; audits and enforces policy)."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        norm_username = normalize_username(username)
        cleaned_display = display_name.strip()
        if len(cleaned_display) < 2 or len(cleaned_display) > 128:
            raise ValidationAppError("Display name must be between 2 and 128 characters.")
        validate_password_policy(password, norm_username)

        now = datetime.now(UTC)
        new_user = UserModel(
            id=str(uuid.uuid4()),
            username=norm_username,
            display_name=cleaned_display,
            password_hash=self._passwords.hash_password(password),
            role=role.value,
            is_active=True,
            must_change_password=require_password_change,
            failed_login_count=0,
            locked_until=None,
            password_updated_at=now,
            created_by=actor.user_id,
            created_at=now,
            updated_at=now,
        )
        session.add(new_user)
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictAppError("USERNAME_EXISTS", "Username already exists.") from exc

        self._audit.record(
            session,
            AuditEventInput(
                event_type="ACCOUNT_CREATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                target_user_id=new_user.id,
                metadata={"username": norm_username, "assigned_role": role.value},
            ),
        )
        return self._to_summary(new_user)

    def list_accounts(
        self,
        session: Session,
        actor: ActorContext,
        *,
        search: str | None = None,
        role: Role | None = None,
        is_active: bool | None = None,
    ) -> list[AccountSummaryView]:
        """List or search accounts for Admin inspection."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        stmt = select(UserModel)
        if search:
            pattern = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(UserModel.username).like(pattern),
                    func.lower(UserModel.display_name).like(pattern),
                )
            )
        if role is not None:
            stmt = stmt.where(UserModel.role == role.value)
        if is_active is not None:
            stmt = stmt.where(UserModel.is_active == is_active)

        stmt = stmt.order_by(UserModel.username.asc())
        rows = session.execute(stmt).scalars().all()
        return [self._to_summary(row) for row in rows]

    def get_account_detail(
        self,
        session: Session,
        actor: ActorContext,
        *,
        target_user_id: str,
    ) -> AccountDetailView:
        """Fetch account status and modification history."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        user = self._require_user(session, target_user_id)
        history = self._audit.query_events(
            session, target_user_id=target_user_id, limit=50
        )
        return AccountDetailView(account=self._to_summary(user), history=history)

    def deactivate_account(
        self,
        session: Session,
        actor: ActorContext,
        *,
        target_user_id: str,
        reauth_password: str,
    ) -> AccountSummaryView:
        """Deactivate target account after Admin re-auth; protect self and last Admin."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        self._verify_admin_reauth(session, actor, reauth_password, "ACCOUNT_DEACTIVATE")
        target = self._require_user(session, target_user_id)

        if target.id == actor.user_id:
            raise ConflictAppError(
                "SELF_DEACTIVATION_FORBIDDEN",
                "Administrators cannot deactivate their own active account.",
            )
        if target.role == Role.ADMIN.value and target.is_active:
            self._ensure_other_active_admin_exists(session, exclude_user_id=target.id)

        target.is_active = False
        target.updated_at = datetime.now(UTC)
        revoked = self._sessions.revoke_all_user_sessions(
            session, target.id, reason="ACCOUNT_DEACTIVATED"
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="ACCOUNT_DEACTIVATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                target_user_id=target.id,
                metadata={"revoked_sessions": revoked},
            ),
        )
        return self._to_summary(target)

    def reactivate_account(
        self,
        session: Session,
        actor: ActorContext,
        *,
        target_user_id: str,
    ) -> AccountSummaryView:
        """Reactivate a deactivated account and clear login lockouts."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        target = self._require_user(session, target_user_id)
        target.is_active = True
        target.failed_login_count = 0
        target.locked_until = None
        target.updated_at = datetime.now(UTC)
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="ACCOUNT_REACTIVATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                target_user_id=target.id,
            ),
        )
        return self._to_summary(target)

    def change_role(
        self,
        session: Session,
        actor: ActorContext,
        *,
        target_user_id: str,
        new_role: Role,
        reauth_password: str,
    ) -> AccountSummaryView:
        """Change a user's role after Admin re-auth; protect self & last active Admin."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        self._verify_admin_reauth(session, actor, reauth_password, "ROLE_CHANGE")
        target = self._require_user(session, target_user_id)

        if target.id == actor.user_id:
            raise ConflictAppError(
                "SELF_ROLE_CHANGE_FORBIDDEN",
                "Users cannot modify their own role.",
            )
        if target.role == Role.ADMIN.value and new_role != Role.ADMIN and target.is_active:
            self._ensure_other_active_admin_exists(session, exclude_user_id=target.id)

        old_role = target.role
        target.role = new_role.value
        target.updated_at = datetime.now(UTC)
        revoked = self._sessions.revoke_all_user_sessions(
            session, target.id, reason="ROLE_CHANGED"
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="ROLE_MODIFIED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                target_user_id=target.id,
                metadata={
                    "old_role": old_role,
                    "new_role": new_role.value,
                    "revoked_sessions": revoked,
                },
            ),
        )
        return self._to_summary(target)

    def reset_password(
        self,
        session: Session,
        actor: ActorContext,
        *,
        target_user_id: str,
        temporary_password: str,
        reauth_password: str,
    ) -> AccountSummaryView:
        """Admin-controlled local password reset with forced change and session invalidation."""
        self._authz.authorize(session, actor, Permission.ACCOUNT_MANAGE)
        self._verify_admin_reauth(session, actor, reauth_password, "PASSWORD_RESET")
        target = self._require_user(session, target_user_id)
        validate_password_policy(temporary_password, target.username)

        now = datetime.now(UTC)
        target.password_hash = self._passwords.hash_password(temporary_password)
        target.must_change_password = True
        target.failed_login_count = 0
        target.locked_until = None
        target.password_updated_at = now
        target.updated_at = now
        revoked = self._sessions.revoke_all_user_sessions(
            session, target.id, reason="ADMIN_PASSWORD_RESET"
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="PASSWORD_RESET",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                target_user_id=target.id,
                metadata={"revoked_sessions": revoked, "must_change_password": True},
            ),
        )
        return self._to_summary(target)

    def _verify_admin_reauth(
        self,
        session: Session,
        actor: ActorContext,
        reauth_password: str,
        operation: str,
    ) -> None:
        admin_user = session.execute(
            select(UserModel).where(UserModel.id == actor.user_id)
        ).scalar_one()
        if not self._passwords.verify_password(admin_user.password_hash, reauth_password):
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="ADMIN_REAUTH_FAILED",
                    result="FAILURE",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={"operation": operation},
                ),
            )
            session.commit()
            raise AuthenticationAppError(
                error_code="REAUTH_FAILED",
                message="Administrator password re-authentication failed.",
            )

    def _ensure_other_active_admin_exists(
        self, session: Session, *, exclude_user_id: str
    ) -> None:
        remaining = session.execute(
            select(func.count(UserModel.id)).where(
                UserModel.role == Role.ADMIN.value,
                UserModel.is_active.is_(True),
                UserModel.id != exclude_user_id,
            )
        ).scalar_one()
        if int(remaining) < 1:
            raise ConflictAppError(
                "LAST_ADMIN_PROTECTED",
                "Cannot remove or deactivate the final usable Administrator account.",
            )

    @staticmethod
    def _require_user(session: Session, user_id: str) -> UserModel:
        user = session.execute(
            select(UserModel).where(UserModel.id == user_id)
        ).scalar_one_or_none()
        if user is None:
            raise ValidationAppError("Target user account was not found.")
        return user

    @staticmethod
    def _to_summary(user: UserModel) -> AccountSummaryView:
        return AccountSummaryView(
            id=user.id,
            username=user.username,
            display_name=user.display_name,
            role=Role(user.role),
            is_active=user.is_active,
            must_change_password=user.must_change_password,
            failed_login_count=user.failed_login_count,
            locked_until=user.locked_until,
            created_at=user.created_at,
            updated_at=user.updated_at,
        )
