"""Centralized deny-by-default authorization policy (RBAC + separation of duties).

Purpose:
    Enforces strict separation between IO (investigation operations) and ADMIN
    (user/audit administration). Every protected backend route validates through
    AuthorizationService rather than scattered ad-hoc role checks.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.exceptions import AuthorizationAppError


class Role(str, Enum):
    """Exact two primary roles supported by CyberInvest AI."""

    IO = "IO"
    ADMIN = "ADMIN"


class Permission(str, Enum):
    """Explicit backend permissions enforced via deny-by-default policy."""

    AUTH_SELF = "AUTH_SELF"
    AUTH_CHANGE_PASSWORD = "AUTH_CHANGE_PASSWORD"  # noqa: S105
    IO_WORKSPACE = "IO_WORKSPACE"
    CASE_ACCESS = "CASE_ACCESS"
    EVIDENCE_PROCESS = "EVIDENCE_PROCESS"
    INVESTIGATION_CHAT = "INVESTIGATION_CHAT"
    INVESTIGATION_ANALYSIS = "INVESTIGATION_ANALYSIS"
    CROSS_CASE_CORRELATION = "CROSS_CASE_CORRELATION"
    INVESTIGATION_GUIDANCE = "INVESTIGATION_GUIDANCE"
    LEGAL_REFERENCE_VIEW = "LEGAL_REFERENCE_VIEW"
    LEGAL_PACKAGE_MANAGE = "LEGAL_PACKAGE_MANAGE"
    REPORT_GENERATE = "REPORT_GENERATE"
    ACCOUNT_MANAGE = "ACCOUNT_MANAGE"
    AUDIT_VIEW = "AUDIT_VIEW"
    AUDIT_EXPORT = "AUDIT_EXPORT"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.IO: frozenset(
        {
            Permission.AUTH_SELF,
            Permission.AUTH_CHANGE_PASSWORD,
            Permission.IO_WORKSPACE,
            Permission.CASE_ACCESS,
            Permission.EVIDENCE_PROCESS,
            Permission.INVESTIGATION_CHAT,
            Permission.INVESTIGATION_ANALYSIS,
            Permission.CROSS_CASE_CORRELATION,
            Permission.INVESTIGATION_GUIDANCE,
            Permission.LEGAL_REFERENCE_VIEW,
            Permission.REPORT_GENERATE,
        }
    ),
    Role.ADMIN: frozenset(
        {
            Permission.AUTH_SELF,
            Permission.AUTH_CHANGE_PASSWORD,
            Permission.ACCOUNT_MANAGE,
            Permission.AUDIT_VIEW,
            Permission.AUDIT_EXPORT,
            Permission.LEGAL_PACKAGE_MANAGE,
        }
    ),
}


@dataclass(frozen=True)
class ActorContext:
    """Backend-resolved authenticated actor identity and session state."""

    user_id: str
    username: str
    display_name: str
    role: Role
    session_id: str
    must_change_password: bool


class AuthorizationService:
    """Centralized deny-by-default RBAC policy engine."""

    def __init__(self, audit_service: AuditService | None = None) -> None:
        self._audit = audit_service or AuditService()

    def has_permission(self, role: Role, permission: Permission) -> bool:
        """Check static RBAC permission matrix (deny-by-default)."""
        allowed = ROLE_PERMISSIONS.get(role, frozenset())
        return permission in allowed

    def authorize(
        self,
        session: Session,
        actor: ActorContext,
        permission: Permission,
        *,
        case_id: str | None = None,
    ) -> ActorContext:
        """Authorize actor for permission (and future case-level check), auditing denials."""
        if not self.has_permission(actor.role, permission):
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="AUTHZ_DENIED",
                    result="DENIED",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={"permission": permission.value, "case_id": case_id},
                ),
            )
            session.commit()
            raise AuthorizationAppError(
                message="You do not have permission to perform this operation."
            )
        # Future CaseService assignment check hooks here when case management is implemented.
        return actor
