"""Local Offline OCR FastAPI routes (capabilities, candidates, jobs, pages, review & verified)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_settings, require_permission
from app.cases import CaseAuthorizationService
from app.config import AppSettings
from app.database import DatabaseManager, get_db_session
from app.exceptions import NotFoundAppError
from app.ocr import OcrJobManager, OcrRepository
from app.schemas.ocr import (
    OcrCandidateFileDTO,
    OcrCapabilitiesResponse,
    OcrJobDTO,
    OcrJobStartRequest,
    OcrPageListResponse,
    OcrPageResultDTO,
    OcrPageReviewRequest,
    OcrPageReviewStatus,
    OcrReviewedVersionDTO,
    VerifiedOcrExtractDTO,
)
from app.security import ActorContext, Permission

router = APIRouter(tags=["local-ocr"])


def _get_db_manager(request: Request) -> DatabaseManager:
    return request.app.state.db_manager


@router.get("/ocr/capabilities", response_model=OcrCapabilitiesResponse)
def get_ocr_capabilities(
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> OcrCapabilitiesResponse:
    return OcrJobManager(settings).get_capabilities(db, actor)


@router.get("/cases/{case_id}/ocr/candidates", response_model=list[OcrCandidateFileDTO])
def list_ocr_candidates(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> list[OcrCandidateFileDTO]:
    return OcrJobManager(settings).list_candidates(db, actor, case_id=case_id)


@router.post("/cases/{case_id}/ocr/jobs", response_model=OcrJobDTO, status_code=202)
def start_ocr_job(
    case_id: str,
    payload: OcrJobStartRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
    db_manager: DatabaseManager = Depends(_get_db_manager),
) -> OcrJobDTO:
    return OcrJobManager(settings).start_ocr_job(
        db, actor, case_id=case_id, payload=payload, db_manager=db_manager
    )


@router.get("/cases/{case_id}/ocr/jobs", response_model=list[OcrJobDTO])
def list_ocr_jobs(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> list[OcrJobDTO]:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    return OcrRepository().list_jobs(db, case_id=case_row.id)


@router.get("/cases/{case_id}/ocr/jobs/{job_id}", response_model=OcrJobDTO)
def get_ocr_job(
    case_id: str,
    job_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> OcrJobDTO:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    dto = OcrRepository().get_job_dto(db, case_id=case_row.id, job_id=job_id)
    if dto is None:
        raise NotFoundAppError(
            error_code="OCR_JOB_NOT_FOUND", message="Authorized OCR job was not found."
        )
    return dto


@router.post("/cases/{case_id}/ocr/jobs/{job_id}/cancel", response_model=OcrJobDTO)
def cancel_ocr_job(
    case_id: str,
    job_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> OcrJobDTO:
    return OcrJobManager(settings).cancel_job(db, actor, case_id=case_id, job_id=job_id)


@router.post("/cases/{case_id}/ocr/jobs/{job_id}/retry", response_model=OcrJobDTO, status_code=202)
def retry_ocr_job(
    case_id: str,
    job_id: str,
    run_async: bool = Query(default=False),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
    db_manager: DatabaseManager = Depends(_get_db_manager),
) -> OcrJobDTO:
    return OcrJobManager(settings).retry_ocr_job(
        db, actor, case_id=case_id, job_id=job_id, db_manager=db_manager, run_async=run_async
    )


@router.get("/cases/{case_id}/ocr/pages", response_model=OcrPageListResponse)
def list_ocr_pages(
    case_id: str,
    job_id: str | None = Query(default=None),
    evidence_file_id: str | None = Query(default=None),
    low_confidence_only: bool = Query(default=False),
    review_status: OcrPageReviewStatus | None = Query(default=None),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> OcrPageListResponse:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    return OcrRepository().list_pages(
        db,
        case_id=case_row.id,
        job_id=job_id,
        evidence_file_id=evidence_file_id,
        low_confidence_only=low_confidence_only,
        review_status=review_status,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/cases/{case_id}/ocr/pages/{page_id}/versions",
    response_model=list[OcrReviewedVersionDTO],
)
def list_ocr_page_versions(
    case_id: str,
    page_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> list[OcrReviewedVersionDTO]:
    return OcrJobManager(settings).list_page_versions(
        db, actor, case_id=case_id, page_id=page_id
    )


@router.post("/cases/{case_id}/ocr/pages/{page_id}/review", response_model=OcrPageResultDTO)
def review_ocr_page(
    case_id: str,
    page_id: str,
    payload: OcrPageReviewRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
    settings: AppSettings = Depends(get_settings),
) -> OcrPageResultDTO:
    return OcrJobManager(settings).review_page(
        db, actor, case_id=case_id, page_id=page_id, payload=payload
    )


@router.get("/cases/{case_id}/ocr/verified-extracts", response_model=list[VerifiedOcrExtractDTO])
def list_verified_ocr_extracts(
    case_id: str,
    evidence_file_id: str | None = Query(default=None),
    job_id: str | None = Query(default=None),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> list[VerifiedOcrExtractDTO]:
    case_row = CaseAuthorizationService().authorize_case_access(db, actor, case_id)
    return OcrRepository().list_verified_extracts(
        db, case_id=case_row.id, evidence_file_id=evidence_file_id, job_id=job_id
    )
