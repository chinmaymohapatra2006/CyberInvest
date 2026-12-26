"""Evidence Parsing, Column Mapping, Job Control & Record Review API routes.

Scoped under /api/v1/cases/{case_id}/processing. Enforces IO authentication,
unlocked session, CSRF, Permission.EVIDENCE_PROCESS (ADMIN denied with 403),
case assignment isolation (404 anti-IDOR), and pre-processing SHA-256 verification.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_settings, require_permission
from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.config import AppSettings
from app.database import DatabaseManager, get_db_session
from app.exceptions import NotFoundAppError
from app.parsing import ParsedRecordRepository, ProcessingJobManager, ValidationOutcome
from app.schemas.evidence import EvidenceClassification
from app.schemas.parsing import (
    ColumnMappingDTO,
    ColumnMappingSaveRequest,
    MappingPreviewResponse,
    ParsedRecordListResponse,
    ProcessingJobDTO,
    ProcessingStartRequest,
    RejectedRecordListResponse,
)
from app.security import ActorContext, Permission

router = APIRouter(prefix="/cases/{case_id}/processing", tags=["evidence-processing"])


def _get_db_manager(request: Request) -> DatabaseManager:
    return request.app.state.db_manager


@router.post("/files/{file_id}/mapping-preview", response_model=MappingPreviewResponse)
def preview_column_mapping(
    case_id: str,
    file_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> MappingPreviewResponse:
    return ProcessingJobManager(settings).preview_mapping(
        db, actor, case_id=case_id, file_id=file_id
    )


@router.put("/files/{file_id}/mapping", response_model=ColumnMappingDTO)
def save_column_mapping(
    case_id: str,
    file_id: str,
    payload: ColumnMappingSaveRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> ColumnMappingDTO:
    return ProcessingJobManager(settings).save_mapping(
        db, actor, case_id=case_id, file_id=file_id, payload=payload
    )


@router.post("/jobs", response_model=ProcessingJobDTO, status_code=202)
def start_processing_job(
    case_id: str,
    payload: ProcessingStartRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
    db_manager: DatabaseManager = Depends(_get_db_manager),
) -> ProcessingJobDTO:
    return ProcessingJobManager(settings).start_processing_job(
        db,
        actor,
        case_id=case_id,
        evidence_file_ids=payload.evidence_file_ids,
        confirm_processing=payload.confirm_processing,
        db_manager=db_manager,
        run_async=payload.run_async,
    )


@router.get("/jobs", response_model=list[ProcessingJobDTO])
def list_processing_jobs(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> list[ProcessingJobDTO]:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    return ParsedRecordRepository().list_jobs(db, case_id=case_row.id)


@router.get("/jobs/{job_id}", response_model=ProcessingJobDTO)
def get_processing_job(
    case_id: str,
    job_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> ProcessingJobDTO:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    dto = ParsedRecordRepository().get_job_dto(db, case_id=case_row.id, job_id=job_id)
    if dto is None:
        raise NotFoundAppError(
            error_code="PROCESSING_JOB_NOT_FOUND",
            message="Authorized processing job was not found.",
        )
    return dto


@router.post("/jobs/{job_id}/cancel", response_model=ProcessingJobDTO)
def cancel_processing_job(
    case_id: str,
    job_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> ProcessingJobDTO:
    return ProcessingJobManager(settings).cancel_job(
        db, actor, case_id=case_id, job_id=job_id
    )


@router.get("/records", response_model=ParsedRecordListResponse)
def list_parsed_records(
    case_id: str,
    category: EvidenceClassification = Query(...),
    job_id: str | None = Query(default=None),
    evidence_file_id: str | None = Query(default=None),
    outcome: ValidationOutcome | None = Query(default=None),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> ParsedRecordListResponse:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    res = ParsedRecordRepository().list_parsed_records(
        db,
        case_id=case_row.id,
        category=category,
        job_id=job_id,
        evidence_file_id=evidence_file_id,
        outcome=outcome,
        page=page,
        page_size=page_size,
    )
    AuditService().record(
        db,
        AuditEventInput(
            event_type="PARSED_RECORDS_REVIEWED",
            result="SUCCESS",
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            metadata={"case_id": case_row.id, "category": category.value, "page": page},
        ),
    )
    return res


@router.get("/rejected", response_model=RejectedRecordListResponse)
def list_rejected_records(
    case_id: str,
    job_id: str | None = Query(default=None),
    evidence_file_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> RejectedRecordListResponse:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    return ParsedRecordRepository().list_rejected_records(
        db,
        case_id=case_row.id,
        job_id=job_id,
        evidence_file_id=evidence_file_id,
        page=page,
        page_size=page_size,
    )
