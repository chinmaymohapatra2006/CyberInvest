"""Scan task lifecycle manager (concurrency bounds, cancellation, crash recovery).

Purpose:
    Coordinates folder scan initiation, prevents uncontrolled concurrent scans,
    supports synchronous or bounded background execution, manages cooperative
    cancellation flags, and marks interrupted scans safely on startup.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.config import AppSettings
from app.database import DatabaseManager
from app.database.evidence_models import EvidenceFolderAssignmentModel, EvidenceScanTaskModel
from app.evidence.inventory import FileInventoryService
from app.exceptions import ConflictAppError, NotFoundAppError, RateLimitAppError
from app.schemas.evidence import ScanTaskDTO, ScanTaskStatus
from app.security import ActorContext, AuthorizationService, Permission

_ACTIVE_SCAN_LOCK = threading.Lock()
_CANCEL_EVENTS: dict[str, threading.Event] = {}


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


class ScanTaskManager:
    """Manages evidence scan tasks with concurrency limits, cancellation, and recovery."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        case_authz: CaseAuthorizationService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._settings = settings
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)

    def start_scan(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        db_manager: DatabaseManager | None = None,
        run_async: bool = True,
    ) -> ScanTaskDTO:
        """Queue and run an evidence folder inventory scan for an authorized case."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        folder = session.execute(
            select(EvidenceFolderAssignmentModel).where(
                EvidenceFolderAssignmentModel.case_id == case_row.id,
                EvidenceFolderAssignmentModel.assignment_status == "ACTIVE",
            )
        ).scalar_one_or_none()
        if folder is None:
            raise ConflictAppError(
                error_code="NO_EVIDENCE_FOLDER_ASSIGNED",
                message="Assign an evidence folder to this case before running an inventory scan.",
            )

        with _ACTIVE_SCAN_LOCK:
            same_case_active = session.execute(
                select(func.count(EvidenceScanTaskModel.id)).where(
                    EvidenceScanTaskModel.case_id == case_row.id,
                    EvidenceScanTaskModel.status.in_(
                        [ScanTaskStatus.QUEUED.value, ScanTaskStatus.RUNNING.value]
                    ),
                )
            ).scalar_one()
            if int(same_case_active) > 0:
                raise ConflictAppError(
                    error_code="SCAN_ALREADY_RUNNING",
                    message="An inventory scan is already running for this case.",
                )

            global_active = session.execute(
                select(func.count(EvidenceScanTaskModel.id)).where(
                    EvidenceScanTaskModel.status.in_(
                        [ScanTaskStatus.QUEUED.value, ScanTaskStatus.RUNNING.value]
                    )
                )
            ).scalar_one()
            if int(global_active) >= self._settings.evidence_max_concurrent_scans:
                raise RateLimitAppError(
                    message=(
                        "Maximum concurrent evidence scans reached. "
                        "Wait for an active scan to finish."
                    )
                )

            now = datetime.now(UTC)
            scan_id = str(uuid.uuid4())
            task_row = EvidenceScanTaskModel(
                id=scan_id,
                case_id=case_row.id,
                folder_assignment_id=folder.id,
                initiated_by_id=actor.user_id,
                status=ScanTaskStatus.QUEUED.value,
                total_discovered=0,
                processed_count=0,
                warning_count=0,
                error_count=0,
                total_bytes_hashed=0,
                cancel_requested=False,
                summary_message="Scan queued.",
                created_at=now,
            )
            session.add(task_row)
            session.flush()
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="EVIDENCE_SCAN_INITIATED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "scan_task_id": scan_id,
                        "folder_assignment_id": folder.id,
                    },
                ),
            )
            session.commit()

            cancel_event = threading.Event()
            _CANCEL_EVENTS[scan_id] = cancel_event

        if not run_async or db_manager is None:
            try:
                inv = FileInventoryService(self._settings, audit_service=self._audit)
                done_task = inv.execute_scan(
                    session,
                    scan_task=task_row,
                    folder_assignment=folder,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    cancel_check=lambda: self._is_cancelled(session, scan_id, cancel_event),
                )
                return self._to_dto(done_task)
            finally:
                _CANCEL_EVENTS.pop(scan_id, None)

        worker = threading.Thread(
            target=self._run_background_scan,
            kwargs={
                "db_manager": db_manager,
                "scan_id": scan_id,
                "folder_id": folder.id,
                "actor_id": actor.user_id,
                "actor_role": actor.role.value,
                "cancel_event": cancel_event,
            },
            daemon=True,
        )
        worker.start()
        return self._to_dto(task_row)

    def _run_background_scan(
        self,
        *,
        db_manager: DatabaseManager,
        scan_id: str,
        folder_id: str,
        actor_id: str,
        actor_role: str,
        cancel_event: threading.Event,
    ) -> None:
        try:
            with db_manager.session_scope() as bg_session:
                scan_task = bg_session.execute(
                    select(EvidenceScanTaskModel).where(EvidenceScanTaskModel.id == scan_id)
                ).scalar_one_or_none()
                folder = bg_session.execute(
                    select(EvidenceFolderAssignmentModel).where(
                        EvidenceFolderAssignmentModel.id == folder_id
                    )
                ).scalar_one_or_none()
                if scan_task is None or folder is None:
                    return
                if scan_task.cancel_requested or cancel_event.is_set():
                    scan_task.status = ScanTaskStatus.CANCELLED.value
                    scan_task.completed_at = datetime.now(UTC)
                    scan_task.summary_message = "Scan cancelled before execution."
                    return
                inv = FileInventoryService(self._settings, audit_service=self._audit)
                inv.execute_scan(
                    bg_session,
                    scan_task=scan_task,
                    folder_assignment=folder,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    cancel_check=lambda: self._is_cancelled(bg_session, scan_id, cancel_event),
                )
        finally:
            _CANCEL_EVENTS.pop(scan_id, None)

    def list_scans(
        self, session: Session, actor: ActorContext, *, case_id: str
    ) -> list[ScanTaskDTO]:
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        rows = (
            session.execute(
                select(EvidenceScanTaskModel)
                .where(EvidenceScanTaskModel.case_id == case_row.id)
                .order_by(desc(EvidenceScanTaskModel.created_at))
                .limit(25)
            )
            .scalars()
            .all()
        )
        return [self._to_dto(r) for r in rows]

    def get_scan(
        self, session: Session, actor: ActorContext, *, case_id: str, scan_id: str
    ) -> ScanTaskDTO:
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        row = session.execute(
            select(EvidenceScanTaskModel).where(
                EvidenceScanTaskModel.id == scan_id,
                EvidenceScanTaskModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundAppError(
                error_code="SCAN_TASK_NOT_FOUND",
                message="Authorized scan task was not found.",
            )
        return self._to_dto(row)

    def cancel_scan(
        self, session: Session, actor: ActorContext, *, case_id: str, scan_id: str
    ) -> ScanTaskDTO:
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        row = session.execute(
            select(EvidenceScanTaskModel).where(
                EvidenceScanTaskModel.id == scan_id,
                EvidenceScanTaskModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundAppError(
                error_code="SCAN_TASK_NOT_FOUND",
                message="Authorized scan task was not found.",
            )
        if row.status in {
            ScanTaskStatus.COMPLETED.value,
            ScanTaskStatus.COMPLETED_WITH_WARNINGS.value,
            ScanTaskStatus.FAILED.value,
            ScanTaskStatus.CANCELLED.value,
        }:
            return self._to_dto(row)

        row.cancel_requested = True
        ev = _CANCEL_EVENTS.get(scan_id)
        if ev is not None:
            ev.set()
        if row.status == ScanTaskStatus.QUEUED.value and ev is None:
            row.status = ScanTaskStatus.CANCELLED.value
            row.completed_at = datetime.now(UTC)
            row.summary_message = "Scan cancelled while queued."
        session.flush()
        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_SCAN_CANCEL_REQUESTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "scan_task_id": row.id},
            ),
        )
        return self._to_dto(row)

    @staticmethod
    def recover_interrupted_scans(session: Session) -> int:
        """Mark leftover QUEUED/RUNNING scans as FAILED after process restart."""
        orphans = (
            session.execute(
                select(EvidenceScanTaskModel).where(
                    EvidenceScanTaskModel.status.in_(
                        [ScanTaskStatus.QUEUED.value, ScanTaskStatus.RUNNING.value]
                    )
                )
            )
            .scalars()
            .all()
        )
        now = datetime.now(UTC)
        for row in orphans:
            row.status = ScanTaskStatus.FAILED.value
            row.completed_at = now
            row.summary_message = (
                "Scan was interrupted before completion (application restarted)."
            )
        session.flush()
        return len(orphans)

    @staticmethod
    def _is_cancelled(
        session: Session, scan_id: str, cancel_event: threading.Event
    ) -> bool:
        if cancel_event.is_set():
            return True
        flag = session.execute(
            select(EvidenceScanTaskModel.cancel_requested).where(
                EvidenceScanTaskModel.id == scan_id
            )
        ).scalar_one_or_none()
        return bool(flag)

    @staticmethod
    def _to_dto(row: EvidenceScanTaskModel) -> ScanTaskDTO:
        return ScanTaskDTO(
            id=row.id,
            case_id=row.case_id,
            folder_assignment_id=row.folder_assignment_id,
            initiated_by_id=row.initiated_by_id,
            status=ScanTaskStatus(row.status),
            total_discovered=row.total_discovered,
            processed_count=row.processed_count,
            warning_count=row.warning_count,
            error_count=row.error_count,
            total_bytes_hashed=row.total_bytes_hashed,
            cancel_requested=row.cancel_requested,
            summary_message=row.summary_message,
            created_at=_as_utc(row.created_at),
            started_at=_as_utc_opt(row.started_at),
            completed_at=_as_utc_opt(row.completed_at),
        )
