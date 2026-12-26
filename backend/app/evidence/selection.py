"""Case-scoped evidence file selection service for future processing.

Purpose:
    Allows authorized IOs to select or deselect inventoried files without
    triggering parsing, enforcing integrity-acknowledgement guards on changed,
    missing, or unreadable files, and auditing all selection changes.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.database.evidence_models import EvidenceFileModel, EvidenceSelectionModel
from app.exceptions import ConflictAppError, NotFoundAppError
from app.schemas.evidence import EvidenceSelectionResponse, IntegrityStatus
from app.security import ActorContext, AuthorizationService, Permission


class EvidenceSelectionService:
    """Manages case-scoped evidence selections for future processing."""

    def __init__(
        self,
        *,
        case_authz: CaseAuthorizationService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)

    def set_selection(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        evidence_file_ids: list[str],
        selected: bool,
    ) -> EvidenceSelectionResponse:
        """Select or deselect inventoried files strictly within the authorized case."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        unique_ids = list(dict.fromkeys(evidence_file_ids))
        files = (
            session.execute(
                select(EvidenceFileModel).where(
                    EvidenceFileModel.case_id == case_row.id,
                    EvidenceFileModel.id.in_(unique_ids),
                )
            )
            .scalars()
            .all()
        )
        if len(files) != len(unique_ids):
            raise NotFoundAppError(
                error_code="EVIDENCE_FILE_NOT_FOUND",
                message="One or more requested evidence files were not found in this case.",
            )

        if selected:
            for f in files:
                if f.integrity_status in {
                    IntegrityStatus.MISSING.value,
                    IntegrityStatus.UNREADABLE.value,
                    IntegrityStatus.VERIFICATION_ERROR.value,
                }:
                    raise ConflictAppError(
                        error_code="EVIDENCE_UNUSABLE_FOR_SELECTION",
                        message=(
                            f"File '{f.filename}' has status {f.integrity_status} and cannot "
                            "be selected for processing."
                        ),
                    )
                if f.requires_change_acknowledgement:
                    raise ConflictAppError(
                        error_code="EVIDENCE_CHANGE_ACK_REQUIRED",
                        message=(
                            f"File '{f.filename}' changed since baseline and must be "
                            "explicitly acknowledged before selection."
                        ),
                    )

        now = datetime.now(UTC)
        updated_count = 0
        for f in files:
            existing = session.execute(
                select(EvidenceSelectionModel).where(
                    EvidenceSelectionModel.case_id == case_row.id,
                    EvidenceSelectionModel.evidence_file_id == f.id,
                )
            ).scalar_one_or_none()
            if existing is None:
                if selected:
                    session.add(
                        EvidenceSelectionModel(
                            id=str(uuid.uuid4()),
                            evidence_file_id=f.id,
                            case_id=case_row.id,
                            selected_by_id=actor.user_id,
                            selected_at=now,
                            is_selected=True,
                        )
                    )
                    updated_count += 1
            elif existing.is_selected != selected:
                existing.is_selected = selected
                existing.selected_by_id = actor.user_id
                existing.selected_at = now
                updated_count += 1

        session.flush()
        event_type = "EVIDENCE_FILE_SELECTED" if selected else "EVIDENCE_FILE_DESELECTED"
        self._audit.record(
            session,
            AuditEventInput(
                event_type=event_type,
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "file_ids": unique_ids,
                    "updated_count": updated_count,
                },
            ),
        )
        return EvidenceSelectionResponse(
            case_id=case_row.id,
            updated_count=updated_count,
            selected=selected,
        )
