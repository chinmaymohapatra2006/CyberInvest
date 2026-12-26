"""On-demand SHA-256 reverification and explicit IO change-acknowledgement service.

Purpose:
    Recomputes raw-byte SHA-256 hashes against preserved baselines, records
    append-only EvidenceHashObservationModel entries, detects missing or
    unreadable files, and logs integrity audit events.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.config import AppSettings
from app.database.evidence_models import (
    EvidenceFileModel,
    EvidenceFolderAssignmentModel,
    EvidenceHashObservationModel,
)
from app.evidence.change_detection import assess_file_change
from app.evidence.file_type_detector import detect_file_type
from app.evidence.filesystem_guard import PathSecurityError
from app.evidence.hashing import HashSizeLimitError, compute_sha256_streaming
from app.evidence.safe_file_access import SafeFileAccessService
from app.exceptions import ConflictAppError, NotFoundAppError
from app.schemas.evidence import EvidenceCategory, IntegrityStatus, InventoryStatus
from app.security import ActorContext, AuthorizationService, Permission


class IntegrityVerificationService:
    """Reverifies evidence files against baselines and records immutable observations."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        case_authz: CaseAuthorizationService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
        file_access: SafeFileAccessService | None = None,
    ) -> None:
        self._settings = settings
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)
        self._file_access = file_access or SafeFileAccessService()

    def verify_file_integrity(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        file_id: str,
    ) -> tuple[EvidenceFileModel, EvidenceHashObservationModel]:
        """Recompute SHA-256 for a single case-scoped evidence file and preserve history."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        ev_file = (
            session.query(EvidenceFileModel)
            .filter(
                EvidenceFileModel.id == file_id,
                EvidenceFileModel.case_id == case_row.id,
            )
            .one_or_none()
        )
        if ev_file is None:
            raise NotFoundAppError(
                error_code="EVIDENCE_FILE_NOT_FOUND",
                message="Authorized evidence file was not found.",
            )

        folder = (
            session.query(EvidenceFolderAssignmentModel)
            .filter(
                EvidenceFolderAssignmentModel.id == ev_file.folder_assignment_id,
                EvidenceFolderAssignmentModel.case_id == case_row.id,
            )
            .one()
        )
        if folder.assignment_status != "ACTIVE":
            raise ConflictAppError(
                error_code="FOLDER_SUPERSEDED",
                message="Evidence file belongs to a superseded folder assignment.",
            )

        now = datetime.now(UTC)
        approved_root = Path(folder.folder_path_resolved)
        obs_kind = "INITIAL_BASELINE" if ev_file.baseline_sha256 is None else "REVERIFY"

        try:
            with self._file_access.open_readonly(approved_root, ev_file.relative_path) as (
                stream,
                size_bytes,
                mtime_epoch,
            ):
                type_res = detect_file_type(
                    stream, filename=ev_file.filename, file_size=size_bytes
                )
                stream.seek(0)
                hash_res = compute_sha256_streaming(
                    stream,
                    chunk_size=self._settings.evidence_hash_chunk_size_bytes,
                    max_bytes=self._settings.evidence_max_file_size_bytes,
                )

            observed_mtime = (
                datetime.fromtimestamp(mtime_epoch, tz=UTC) if mtime_epoch is not None else None
            )
            assessment = assess_file_change(
                baseline_sha256=ev_file.baseline_sha256,
                baseline_size_bytes=ev_file.size_bytes,
                baseline_modified_at=ev_file.file_modified_at,
                baseline_category=EvidenceCategory(ev_file.detected_category),
                observed_sha256=hash_res.digest_hex,
                observed_size_bytes=size_bytes,
                observed_modified_at=observed_mtime,
                observed_category=type_res.detected_category,
            )

            if ev_file.baseline_sha256 is None:
                ev_file.baseline_sha256 = hash_res.digest_hex
                ev_file.size_bytes = size_bytes
                ev_file.file_modified_at = observed_mtime

            ev_file.latest_sha256 = hash_res.digest_hex
            ev_file.integrity_status = assessment.integrity_status.value
            if assessment.integrity_status == IntegrityStatus.CHANGED:
                ev_file.inventory_status = InventoryStatus.WARNING.value
                ev_file.requires_change_acknowledgement = True
                ev_file.warning_detail = assessment.detail
            else:
                ev_file.requires_change_acknowledgement = False
                if assessment.has_warning:
                    ev_file.inventory_status = InventoryStatus.WARNING.value
                    ev_file.warning_detail = assessment.detail
                elif type_res.warning_detail:
                    ev_file.inventory_status = InventoryStatus.WARNING.value
                    ev_file.warning_detail = type_res.warning_detail
                else:
                    ev_file.inventory_status = InventoryStatus.INVENTORIED.value
                    ev_file.warning_detail = None

            obs = EvidenceHashObservationModel(
                id=str(uuid.uuid4()),
                evidence_file_id=ev_file.id,
                case_id=case_row.id,
                scan_task_id=None,
                algorithm=hash_res.algorithm,
                hash_value=hash_res.digest_hex,
                file_size_bytes=size_bytes,
                duration_ms=hash_res.duration_ms,
                observed_at=now,
                observed_by_id=actor.user_id,
                observation_kind=obs_kind,
                verification_result=assessment.integrity_status.value,
                detail=assessment.detail,
            )
            session.add(obs)
            session.flush()

            event_type = (
                "HASH_MISMATCH"
                if assessment.integrity_status == IntegrityStatus.CHANGED
                else "HASH_VERIFIED"
            )
            self._audit.record(
                session,
                AuditEventInput(
                    event_type=event_type,
                    result=(
                        "FAILURE"
                        if assessment.integrity_status == IntegrityStatus.CHANGED
                        else "SUCCESS"
                    ),
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "evidence_file_id": ev_file.id,
                        "verification_result": assessment.integrity_status.value,
                    },
                ),
            )
            return ev_file, obs

        except FileNotFoundError:
            return self._record_error_observation(
                session,
                actor=actor,
                ev_file=ev_file,
                now=now,
                obs_kind=obs_kind,
                result=IntegrityStatus.MISSING,
                inv_status=InventoryStatus.MISSING,
                detail="Evidence file is missing from assigned folder.",
                event_type="FILE_MISSING_DETECTED",
            )
        except (PermissionError, PathSecurityError) as exc:
            return self._record_error_observation(
                session,
                actor=actor,
                ev_file=ev_file,
                now=now,
                obs_kind=obs_kind,
                result=IntegrityStatus.UNREADABLE,
                inv_status=InventoryStatus.ERROR,
                detail=str(exc),
                event_type="HASH_VERIFICATION_FAILED",
            )
        except (HashSizeLimitError, OSError) as exc:
            return self._record_error_observation(
                session,
                actor=actor,
                ev_file=ev_file,
                now=now,
                obs_kind=obs_kind,
                result=IntegrityStatus.VERIFICATION_ERROR,
                inv_status=InventoryStatus.ERROR,
                detail=str(exc),
                event_type="HASH_VERIFICATION_FAILED",
            )

    def acknowledge_changed_file(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        file_id: str,
        reason: str,
    ) -> EvidenceFileModel:
        """Record explicit IO authorization acknowledging a detected file change."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        ev_file = (
            session.query(EvidenceFileModel)
            .filter(
                EvidenceFileModel.id == file_id,
                EvidenceFileModel.case_id == case_row.id,
            )
            .one_or_none()
        )
        if ev_file is None:
            raise NotFoundAppError(
                error_code="EVIDENCE_FILE_NOT_FOUND",
                message="Authorized evidence file was not found.",
            )
        if ev_file.integrity_status != IntegrityStatus.CHANGED.value:
            raise ConflictAppError(
                error_code="FILE_NOT_IN_CHANGED_STATE",
                message="Only CHANGED files require change acknowledgement.",
            )

        now = datetime.now(UTC)
        ev_file.requires_change_acknowledgement = False
        ev_file.change_acknowledged_by_id = actor.user_id
        ev_file.change_acknowledged_at = now
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_CHANGE_ACKNOWLEDGED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "evidence_file_id": ev_file.id,
                    "reason": reason,
                },
            ),
        )
        return ev_file

    def _record_error_observation(
        self,
        session: Session,
        *,
        actor: ActorContext,
        ev_file: EvidenceFileModel,
        now: datetime,
        obs_kind: str,
        result: IntegrityStatus,
        inv_status: InventoryStatus,
        detail: str,
        event_type: str,
    ) -> tuple[EvidenceFileModel, EvidenceHashObservationModel]:
        ev_file.integrity_status = result.value
        ev_file.inventory_status = inv_status.value
        ev_file.warning_detail = detail[:512]
        ev_file.requires_change_acknowledgement = True
        obs = EvidenceHashObservationModel(
            id=str(uuid.uuid4()),
            evidence_file_id=ev_file.id,
            case_id=ev_file.case_id,
            scan_task_id=None,
            algorithm="SHA-256",
            hash_value=None,
            file_size_bytes=None,
            duration_ms=0,
            observed_at=now,
            observed_by_id=actor.user_id,
            observation_kind=obs_kind,
            verification_result=result.value,
            detail=detail[:512],
        )
        session.add(obs)
        session.flush()
        self._audit.record(
            session,
            AuditEventInput(
                event_type=event_type,
                result="FAILURE",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": ev_file.case_id,
                    "evidence_file_id": ev_file.id,
                    "verification_result": result.value,
                },
            ),
        )
        return ev_file, obs
