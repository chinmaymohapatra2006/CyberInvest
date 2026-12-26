"""FastAPI routes for deterministic investigation analysis and authorized cross-case discovery."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.analysis import AnalysisJobManager
from app.api.v1.dependencies import require_permission
from app.database import get_db_session
from app.schemas.analysis import (
    AnalysisJobDetailResponse,
    AnalysisJobDTO,
    AnalysisParametersInput,
    CreateAnalysisJobRequest,
    CrossCaseCorrelationRequest,
)
from app.security import ActorContext, Permission

router = APIRouter(tags=["investigation-analysis"])


def _get_analysis_manager(request: Request) -> AnalysisJobManager:
    mgr = getattr(request.app.state, "analysis_job_manager", None)
    if mgr is None:
        mgr = AnalysisJobManager()
        request.app.state.analysis_job_manager = mgr
    return mgr


@router.post(
    "/cases/{case_id}/analysis/jobs",
    response_model=AnalysisJobDetailResponse,
    status_code=201,
)
def run_case_analysis(
    case_id: str,
    payload: CreateAnalysisJobRequest,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_ANALYSIS)),
    session: Session = Depends(get_db_session),
    mgr: AnalysisJobManager = Depends(_get_analysis_manager),
) -> AnalysisJobDetailResponse:
    """Create and execute a deterministic analysis job scoped strictly to an authorized case."""
    return mgr.create_and_run_job(
        session,
        actor,
        case_id,
        payload.analysis_type,
        payload.parameters,
    )


@router.get("/cases/{case_id}/analysis/jobs", response_model=list[AnalysisJobDTO])
def list_case_analysis_jobs(
    case_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_ANALYSIS)),
    session: Session = Depends(get_db_session),
    mgr: AnalysisJobManager = Depends(_get_analysis_manager),
) -> list[AnalysisJobDTO]:
    """List analysis job history for an authorized case."""
    return mgr.list_jobs(session, actor, case_id, limit=limit)


@router.get(
    "/cases/{case_id}/analysis/jobs/{job_id}",
    response_model=AnalysisJobDetailResponse,
)
def get_case_analysis_job(
    case_id: str,
    job_id: str,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_ANALYSIS)),
    session: Session = Depends(get_db_session),
    mgr: AnalysisJobManager = Depends(_get_analysis_manager),
) -> AnalysisJobDetailResponse:
    """Retrieve job metadata and provenance-backed deterministic findings."""
    return mgr.get_job_detail(session, actor, case_id, job_id)


@router.post(
    "/cases/{case_id}/analysis/jobs/{job_id}/cancel",
    response_model=AnalysisJobDTO,
)
def cancel_case_analysis_job(
    case_id: str,
    job_id: str,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_ANALYSIS)),
    session: Session = Depends(get_db_session),
    mgr: AnalysisJobManager = Depends(_get_analysis_manager),
) -> AnalysisJobDTO:
    """Cancel an active or queued analysis job."""
    return mgr.cancel_job(session, actor, case_id, job_id)


@router.post(
    "/cases/{case_id}/analysis/jobs/{job_id}/retry",
    response_model=AnalysisJobDetailResponse,
)
def retry_case_analysis_job(
    case_id: str,
    job_id: str,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_ANALYSIS)),
    session: Session = Depends(get_db_session),
    mgr: AnalysisJobManager = Depends(_get_analysis_manager),
) -> AnalysisJobDetailResponse:
    """Retry FAILED/CANCELLED analysis or return COMPLETED results idempotently."""
    return mgr.retry_job(session, actor, case_id, job_id)


@router.post("/analysis/cross-case", response_model=AnalysisJobDetailResponse, status_code=201)
def run_cross_case_correlation(
    payload: CrossCaseCorrelationRequest,
    actor: ActorContext = Depends(require_permission(Permission.CROSS_CASE_CORRELATION)),
    session: Session = Depends(get_db_session),
    mgr: AnalysisJobManager = Depends(_get_analysis_manager),
) -> AnalysisJobDetailResponse:
    """Discover common identifiers strictly across cases assigned to the requesting IO."""
    return mgr.create_and_run_job(
        session,
        actor,
        payload.anchor_case_id,
        "CROSS_CASE_CORRELATION",
        AnalysisParametersInput(target_identifier=payload.target_identifier),
    )
