"""Manual evidence folder assignment and explicit reassignment service.

Purpose:
    Enforces exactly one active evidence folder per authorized case, requires
    explicit confirmation for initial assignment and explicit confirmation + reason
    for reassignment, never auto-creates folders, and preserves assignment history.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.database.auth_models import UserModel
from app.database.evidence_models import EvidenceFolderAssignmentModel
from app.evidence.filesystem_guard import validate_evidence_root_folder
from app.exceptions import ConflictAppError, ValidationAppError
from app.schemas.evidence import FolderAssignmentDTO, FolderStateResponse
from app.security import ActorContext, AuthorizationService, Permission


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


class FolderAssignmentService:
    """Manages explicit per-case local evidence folder assignments."""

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

    def get_folder_state(
        self, session: Session, actor: ActorContext, *, case_id: str
    ) -> FolderStateResponse:
        """Return active folder assignment and reassignment history for an authorized case."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        rows = (
            session.execute(
                select(EvidenceFolderAssignmentModel, UserModel.username)
                .join(UserModel, EvidenceFolderAssignmentModel.assigned_by_id == UserModel.id)
                .where(EvidenceFolderAssignmentModel.case_id == case_row.id)
                .order_by(desc(EvidenceFolderAssignmentModel.assigned_at))
            )
            .all()
        )
        dtos = [self._to_dto(row, username) for row, username in rows]
        active = next((d for d in dtos if d.assignment_status == "ACTIVE"), None)
        return FolderStateResponse(case_id=case_row.id, active_assignment=active, history=dtos)

    def assign_folder(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        raw_folder_path: str,
        confirm_assignment: bool,
    ) -> FolderAssignmentDTO:
        """Assign an initial local evidence folder to a case (never auto-creates)."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        if not confirm_assignment:
            raise ValidationAppError("Explicit assignment confirmation is required.")

        existing_active = session.execute(
            select(EvidenceFolderAssignmentModel).where(
                EvidenceFolderAssignmentModel.case_id == case_row.id,
                EvidenceFolderAssignmentModel.assignment_status == "ACTIVE",
            )
        ).scalar_one_or_none()
        if existing_active is not None:
            raise ConflictAppError(
                error_code="FOLDER_ALREADY_ASSIGNED",
                message=(
                    "Case already has an active evidence folder. "
                    "Use the explicit reassignment workflow to change it."
                ),
            )

        resolved_path = validate_evidence_root_folder(raw_folder_path)
        now = datetime.now(UTC)
        row = EvidenceFolderAssignmentModel(
            id=str(uuid.uuid4()),
            case_id=case_row.id,
            folder_path_resolved=str(resolved_path),
            folder_name=resolved_path.name or str(resolved_path),
            assigned_by_id=actor.user_id,
            assigned_at=now,
            assignment_status="ACTIVE",
            previous_assignment_id=None,
            reassignment_reason=None,
            superseded_at=None,
            superseded_by_id=None,
        )
        session.add(row)
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictAppError(
                error_code="FOLDER_ASSIGNMENT_CONFLICT",
                message="Concurrent folder assignment detected for this case.",
            ) from exc

        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_FOLDER_ASSIGNED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "assignment_id": row.id,
                    "folder_name": row.folder_name,
                },
            ),
        )
        return self._to_dto(row, actor.username)

    def reassign_folder(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        raw_folder_path: str,
        confirm_reassignment: bool,
        reason: str,
    ) -> FolderAssignmentDTO:
        """Explicitly replace an active evidence folder while preserving history."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        if not confirm_reassignment:
            raise ValidationAppError(
                "Explicit reassignment confirmation is required before replacing a folder."
            )

        current_active = session.execute(
            select(EvidenceFolderAssignmentModel).where(
                EvidenceFolderAssignmentModel.case_id == case_row.id,
                EvidenceFolderAssignmentModel.assignment_status == "ACTIVE",
            )
        ).scalar_one_or_none()
        if current_active is None:
            raise ConflictAppError(
                error_code="NO_ACTIVE_FOLDER",
                message="No active evidence folder exists to reassign. Use initial assignment.",
            )

        resolved_path = validate_evidence_root_folder(raw_folder_path)
        if str(resolved_path) == current_active.folder_path_resolved:
            raise ConflictAppError(
                error_code="SAME_FOLDER_REASSIGNMENT",
                message="Selected folder is already the active evidence folder for this case.",
            )

        now = datetime.now(UTC)
        current_active.assignment_status = "SUPERSEDED"
        current_active.superseded_at = now
        current_active.superseded_by_id = actor.user_id
        session.flush()

        new_row = EvidenceFolderAssignmentModel(
            id=str(uuid.uuid4()),
            case_id=case_row.id,
            folder_path_resolved=str(resolved_path),
            folder_name=resolved_path.name or str(resolved_path),
            assigned_by_id=actor.user_id,
            assigned_at=now,
            assignment_status="ACTIVE",
            previous_assignment_id=current_active.id,
            reassignment_reason=reason,
            superseded_at=None,
            superseded_by_id=None,
        )
        session.add(new_row)
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_FOLDER_REASSIGNED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "previous_assignment_id": current_active.id,
                    "new_assignment_id": new_row.id,
                    "previous_folder_name": current_active.folder_name,
                    "new_folder_name": new_row.folder_name,
                    "reason": reason,
                },
            ),
        )
        return self._to_dto(new_row, actor.username)

    @staticmethod
    def _to_dto(row: EvidenceFolderAssignmentModel, username: str) -> FolderAssignmentDTO:
        return FolderAssignmentDTO(
            id=row.id,
            case_id=row.case_id,
            folder_name=row.folder_name,
            assigned_by_id=row.assigned_by_id,
            assigned_by_username=username,
            assigned_at=_as_utc(row.assigned_at),
            assignment_status=row.assignment_status,  # type: ignore[arg-type]
            previous_assignment_id=row.previous_assignment_id,
            reassignment_reason=row.reassignment_reason,
            superseded_at=_as_utc_opt(row.superseded_at),
        )
