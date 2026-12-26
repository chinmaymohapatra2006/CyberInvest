"""Case-level authorization & anti-IDOR boundary.

Purpose:
    Enforces strict separation between IO and ADMIN (ADMIN always receives 403)
    and verifies active CaseAssignmentModel membership for every case-scoped operation.
    Unauthorized or non-existent case IDs return identical 404 responses to prevent
    IDOR enumeration.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.database.case_models import CaseAssignmentModel, CaseModel
from app.exceptions import NotFoundAppError
from app.security import ActorContext, AuthorizationService, Permission


class CaseAuthorizationService:
    """Backend-enforced case access and isolation policy."""

    def __init__(
        self,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)

    def authorize_io_case_capability(self, session: Session, actor: ActorContext) -> ActorContext:
        """Ensure actor holds IO role and Permission.CASE_ACCESS (ADMIN receives 403)."""
        return self._authz.authorize(session, actor, Permission.CASE_ACCESS)

    def authorize_case_access(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
    ) -> CaseModel:
        """Verify IO capability and active case assignment; prevent IDOR leaks."""
        self.authorize_io_case_capability(session, actor)

        # Validate UUID shape uniformly without revealing existence.
        try:
            normalized_id = str(uuid.UUID(case_id.strip()))
        except ValueError:
            raise NotFoundAppError(
                error_code="CASE_NOT_FOUND",
                message="Authorized case was not found.",
            ) from None

        stmt = (
            select(CaseModel)
            .join(CaseAssignmentModel, CaseAssignmentModel.case_id == CaseModel.id)
            .where(
                CaseModel.id == normalized_id,
                CaseAssignmentModel.user_id == actor.user_id,
                CaseAssignmentModel.is_active.is_(True),
            )
        )
        case_row = session.execute(stmt).scalar_one_or_none()
        if case_row is None:
            # Check existence internally solely to record cross-case denial in security audit.
            exists = session.execute(
                select(CaseModel.id).where(CaseModel.id == normalized_id)
            ).scalar_one_or_none()
            if exists is not None:
                self._audit.record(
                    session,
                    AuditEventInput(
                        event_type="CASE_ACCESS_DENIED",
                        result="DENIED",
                        actor_id=actor.user_id,
                        actor_role=actor.role.value,
                        metadata={"case_id": normalized_id, "reason": "NOT_ASSIGNED"},
                    ),
                )
                session.commit()
            raise NotFoundAppError(
                error_code="CASE_NOT_FOUND",
                message="Authorized case was not found.",
            )
        return case_row
