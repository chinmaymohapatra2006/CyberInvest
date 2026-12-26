"""Tool permission and case-scope validation gate for deterministic agent tools."""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from app.cases import CaseAuthorizationService
from app.exceptions import AuthorizationAppError
from app.security import ActorContext, AuthorizationService, Permission


class ToolAuthSpecProtocol(Protocol):
    """Subset of RegisteredToolSpec needed by ToolPermissionValidator."""

    tool_id: str
    required_permission: Permission
    requires_case_access: bool


class ToolPermissionValidator:
    """Validates actor permissions and case ownership before any tool runs."""

    def __init__(
        self,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
    ) -> None:
        self._authz = authz_service or AuthorizationService()
        self._case_authz = case_authz or CaseAuthorizationService(self._authz)

    def check_tool_permission(
        self,
        *,
        actor: ActorContext,
        spec: ToolAuthSpecProtocol,
    ) -> None:
        """Fast static RBAC check (used both pre-execution and on model proposals)."""
        if not self._authz.has_permission(actor.role, Permission.INVESTIGATION_CHAT):
            raise AuthorizationAppError(
                message="Investigation chat permission is required for agent tool execution."
            )
        if not self._authz.has_permission(actor.role, spec.required_permission):
            raise AuthorizationAppError(
                message=(
                    f"Role '{actor.role.value}' is not authorized for tool '{spec.tool_id}'."
                )
            )

    def authorize_tool_execution(
        self,
        session: Session,
        *,
        actor: ActorContext,
        case_id: str,
        spec: ToolAuthSpecProtocol,
        supplied_case_id: str | None = None,
    ) -> str:
        """Full backend DB + RBAC verification returning authorized case crime_number."""
        if supplied_case_id is not None and supplied_case_id != case_id:
            raise AuthorizationAppError(
                message="Tool arguments referenced a case differing from the active conversation."
            )

        self._authz.authorize(session, actor, Permission.INVESTIGATION_CHAT, case_id=case_id)
        self._authz.authorize(session, actor, spec.required_permission, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        return case_row.crime_number
