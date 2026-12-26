"""Pydantic request and response schemas for authentication, sessions, accounts, and audit."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.security import Role


class BootstrapStatusResponse(BaseModel):
    """Public non-sensitive indicator of whether initial Admin setup is needed."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    bootstrap_required: bool


class BootstrapAdminRequest(BaseModel):
    """Explicit initial Administrator setup request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    setup_token: str = Field(..., min_length=1, max_length=256)
    username: str = Field(..., min_length=3, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)


class LoginRequest(BaseModel):
    """Username-and-password authentication request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class UnlockRequest(BaseModel):
    """Password re-authentication payload to unlock a locked session."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    password: str = Field(..., min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    """Self-service password change payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=1, max_length=256)


class AuthenticatedUserDTO(BaseModel):
    """Safe authenticated user identity returned to the UI."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_id: str
    username: str
    display_name: str
    role: Role
    must_change_password: bool


class SessionStatusResponse(BaseModel):
    """Authoritative session state returned by login, unlock, and session polling."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    authenticated: bool
    is_locked: bool
    user: AuthenticatedUserDTO
    csrf_token: str | None = None
    last_activity_at: datetime
    expires_at: datetime
    inactivity_lock_seconds: int


class CreateAccountRequest(BaseModel):
    """Admin-only account creation payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    display_name: str = Field(..., min_length=2, max_length=128)
    password: str = Field(..., min_length=1, max_length=256)
    role: Role
    require_password_change: bool = True


class AdminReauthRequest(BaseModel):
    """Admin password re-authentication payload for high-risk actions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reauth_password: str = Field(..., min_length=1, max_length=256)


class ChangeRoleRequest(BaseModel):
    """Admin-only role update payload requiring re-authentication."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    new_role: Role
    reauth_password: str = Field(..., min_length=1, max_length=256)


class AdminResetPasswordRequest(BaseModel):
    """Admin-controlled local password reset payload requiring re-authentication."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    temporary_password: str = Field(..., min_length=1, max_length=256)
    reauth_password: str = Field(..., min_length=1, max_length=256)


class AccountSummaryDTO(BaseModel):
    """Safe account summary (never exposes password_hash or session secrets)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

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


class AuditEventDTO(BaseModel):
    """Safe audit record representation for Admin viewing and export."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    sequence_no: int
    occurred_at: datetime
    actor_id: str | None
    actor_role: str
    attempted_username: str | None
    event_type: str
    result: str
    target_user_id: str | None
    metadata: dict[str, Any]
    prev_hash: str
    entry_hash: str


class AccountDetailResponse(BaseModel):
    """Account detail paired with audit history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    account: AccountSummaryDTO
    history: list[AuditEventDTO]


class AuditListResponse(BaseModel):
    """Paginated audit log list with chain verification status."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    chain_valid: bool
    checked_count: int
    broken_sequence_no: int | None
    events: list[AuditEventDTO]


class IoDashboardSummaryResponse(BaseModel):
    """Non-placeholder IO summary proving backend RBAC separation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    officer_username: str
    officer_display_name: str
    role: Role
    case_module_status: str
    evidence_module_status: str
    chat_module_status: str
    reports_module_status: str
