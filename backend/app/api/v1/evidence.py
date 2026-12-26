"""Evidence Folder Assignment, Inventory, Integrity & Selection API routes.

Scoped under /api/v1/cases/{case_id}/evidence. Every route enforces:
    - Authenticated, active, unlocked IO session
    - CSRF validation on state-changing requests
    - Permission.EVIDENCE_PROCESS (ADMIN strictly denied with HTTP 403)
    - Case-level assignment & isolation via CaseAuthorizationService
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_settings, require_permission
from app.cases import CaseAuthorizationService
from app.config import AppSettings
from app.database import DatabaseManager, get_db_session
from app.evidence import (
    EvidenceFilterParams,
    EvidenceRepository,
    EvidenceSelectionService,
    FileClassificationService,
    FolderAssignmentService,
    IntegrityVerificationService,
    ScanTaskManager,
)
from app.exceptions import NotFoundAppError
from app.schemas.evidence import (
    AcknowledgeChangeRequest,
    ClassificationUpdateRequest,
    EvidenceCategory,
    EvidenceClassification,
    EvidenceFileDetailDTO,
    EvidenceFileDTO,
    EvidenceListResponse,
    EvidenceSelectionRequest,
    EvidenceSelectionResponse,
    FolderAssignmentDTO,
    FolderAssignRequest,
    FolderReassignRequest,
    FolderStateResponse,
    IntegrityStatus,
    ScanStartRequest,
    ScanTaskDTO,
)
from app.security import ActorContext, Permission

router = APIRouter(prefix="/cases/{case_id}/evidence", tags=["evidence"])


def _get_db_manager(request: Request) -> DatabaseManager:
    return request.app.state.db_manager


@router.get("/folder", response_model=FolderStateResponse)
def get_folder_assignment(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> FolderStateResponse:
    return FolderAssignmentService().get_folder_state(db, actor, case_id=case_id)


@router.post("/folder", response_model=FolderAssignmentDTO, status_code=201)
def assign_evidence_folder(
    case_id: str,
    payload: FolderAssignRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> FolderAssignmentDTO:
    return FolderAssignmentService().assign_folder(
        db,
        actor,
        case_id=case_id,
        raw_folder_path=payload.folder_path,
        confirm_assignment=payload.confirm_assignment,
    )


@router.post("/folder/reassign", response_model=FolderAssignmentDTO)
def reassign_evidence_folder(
    case_id: str,
    payload: FolderReassignRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> FolderAssignmentDTO:
    return FolderAssignmentService().reassign_folder(
        db,
        actor,
        case_id=case_id,
        raw_folder_path=payload.folder_path,
        confirm_reassignment=payload.confirm_reassignment,
        reason=payload.reason,
    )


@router.post("/scans", response_model=ScanTaskDTO, status_code=202)
def start_evidence_scan(
    case_id: str,
    payload: ScanStartRequest | None = None,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
    db_manager: DatabaseManager = Depends(_get_db_manager),
) -> ScanTaskDTO:
    run_async = payload.run_async if payload is not None else True
    return ScanTaskManager(settings).start_scan(
        db,
        actor,
        case_id=case_id,
        db_manager=db_manager,
        run_async=run_async,
    )


@router.get("/scans", response_model=list[ScanTaskDTO])
def list_evidence_scans(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> list[ScanTaskDTO]:
    return ScanTaskManager(settings).list_scans(db, actor, case_id=case_id)


@router.get("/scans/{scan_id}", response_model=ScanTaskDTO)
def get_evidence_scan(
    case_id: str,
    scan_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> ScanTaskDTO:
    return ScanTaskManager(settings).get_scan(db, actor, case_id=case_id, scan_id=scan_id)


@router.post("/scans/{scan_id}/cancel", response_model=ScanTaskDTO)
def cancel_evidence_scan(
    case_id: str,
    scan_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> ScanTaskDTO:
    return ScanTaskManager(settings).cancel_scan(db, actor, case_id=case_id, scan_id=scan_id)


@router.get("/files", response_model=EvidenceListResponse)
def list_evidence_files(
    case_id: str,
    search: str | None = Query(default=None, max_length=100),
    category: EvidenceCategory | None = Query(default=None),
    classification: EvidenceClassification | None = Query(default=None),
    integrity_status: IntegrityStatus | None = Query(default=None),
    selected_only: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> EvidenceListResponse:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    filters = EvidenceFilterParams(
        search=search,
        category=category,
        classification=classification,
        integrity_status=integrity_status,
        selected_only=selected_only,
        page=page,
        page_size=page_size,
    )
    return EvidenceRepository().list_files(db, case_id=case_row.id, filters=filters)


@router.get("/files/{file_id}", response_model=EvidenceFileDetailDTO)
def get_evidence_file_detail(
    case_id: str,
    file_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> EvidenceFileDetailDTO:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    detail = EvidenceRepository().get_file_detail(db, case_id=case_row.id, file_id=file_id)
    if detail is None:
        raise NotFoundAppError(
            error_code="EVIDENCE_FILE_NOT_FOUND",
            message="Authorized evidence file was not found.",
        )
    return detail


@router.post("/files/{file_id}/verify", response_model=EvidenceFileDetailDTO)
def verify_evidence_file(
    case_id: str,
    file_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> EvidenceFileDetailDTO:
    IntegrityVerificationService(settings).verify_file_integrity(
        db, actor, case_id=case_id, file_id=file_id
    )
    detail = EvidenceRepository().get_file_detail(db, case_id=case_id, file_id=file_id)
    assert detail is not None
    return detail


@router.post("/files/{file_id}/acknowledge-change", response_model=EvidenceFileDTO)
def acknowledge_evidence_change(
    case_id: str,
    file_id: str,
    payload: AcknowledgeChangeRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> EvidenceFileDTO:
    IntegrityVerificationService(settings).acknowledge_changed_file(
        db, actor, case_id=case_id, file_id=file_id, reason=payload.reason
    )
    detail = EvidenceRepository().get_file_detail(db, case_id=case_id, file_id=file_id)
    assert detail is not None
    return detail.file


@router.patch("/files/{file_id}/classification", response_model=EvidenceFileDTO)
def update_evidence_classification(
    case_id: str,
    file_id: str,
    payload: ClassificationUpdateRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> EvidenceFileDTO:
    FileClassificationService().update_classification(
        db,
        actor,
        case_id=case_id,
        file_id=file_id,
        classification=payload.classification,
        action=payload.action,
    )
    detail = EvidenceRepository().get_file_detail(db, case_id=case_id, file_id=file_id)
    assert detail is not None
    return detail.file


@router.post("/selections", response_model=EvidenceSelectionResponse)
def set_evidence_selections(
    case_id: str,
    payload: EvidenceSelectionRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> EvidenceSelectionResponse:
    return EvidenceSelectionService().set_selection(
        db,
        actor,
        case_id=case_id,
        evidence_file_ids=payload.evidence_file_ids,
        selected=payload.selected,
    )
