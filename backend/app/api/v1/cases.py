"""Case Management HTTP API routes (/api/v1/cases).

All routes enforce IO authentication, unlocked session, CSRF (on mutations),
and strict backend case isolation via CaseService & CaseAuthorizationService.
ADMIN accounts are strictly denied (HTTP 403).
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_permission
from app.cases import CaseFilterParams, CaseService
from app.database import get_db_session
from app.schemas.cases import (
    CaseCreateRequest,
    CaseDashboardSummaryDTO,
    CaseDetailDTO,
    CaseListResponse,
    CaseReopenRequest,
    CaseSortField,
    CaseStatus,
    CaseStatusChangeRequest,
    CaseUpdateRequest,
    SortOrder,
)
from app.security import ActorContext, Permission

router = APIRouter(prefix="/cases", tags=["cases"])


def _get_case_service() -> CaseService:
    return CaseService()


@router.get("/dashboard", response_model=CaseDashboardSummaryDTO)
def read_case_dashboard(
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseDashboardSummaryDTO:
    """Return authorized IO case counts and recently accessed cases."""
    return svc.get_dashboard_summary(db, actor)


@router.get("", response_model=CaseListResponse)
def list_cases(
    search: str | None = Query(default=None, max_length=100),
    status_filter: CaseStatus | None = Query(default=None, alias="status"),
    police_station: str | None = Query(default=None, max_length=128),
    district: str | None = Query(default=None, max_length=128),
    incident_date_from: date | None = Query(default=None),
    incident_date_to: date | None = Query(default=None),
    sort_by: CaseSortField = Query(default="last_activity_at"),
    sort_order: SortOrder = Query(default="desc"),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=50),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseListResponse:
    """List authorized IO cases with bounded pagination, filtering, search, and sorting."""
    filters = CaseFilterParams(
        search=search,
        status=status_filter,
        police_station=police_station,
        district=district,
        incident_date_from=incident_date_from,
        incident_date_to=incident_date_to,
        sort_by=sort_by,
        sort_order=sort_order,
        page=page,
        page_size=page_size,
    )
    return svc.list_cases(db, actor, filters)


@router.post("", response_model=CaseDetailDTO, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreateRequest,
    response: Response,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseDetailDTO:
    """Create a new investigation case (with optional idempotency_key)."""
    detail, created_new = svc.create_case(db, actor, payload)
    if not created_new:
        response.status_code = status.HTTP_200_OK
    return detail


@router.get("/{case_id}", response_model=CaseDetailDTO)
def get_case_detail(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseDetailDTO:
    """Return authorized case detail and activity history (anti-IDOR 404)."""
    return svc.get_case_detail(db, actor, case_id=case_id)


@router.patch("/{case_id}", response_model=CaseDetailDTO)
def update_case(
    case_id: str,
    payload: CaseUpdateRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseDetailDTO:
    """Update permitted case fields (blocked if CLOSED or version conflict)."""
    return svc.update_case(db, actor, case_id=case_id, payload=payload)


@router.post("/{case_id}/status", response_model=CaseDetailDTO)
def change_case_status(
    case_id: str,
    payload: CaseStatusChangeRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseDetailDTO:
    """Transition case status according to lifecycle rules."""
    return svc.change_status(db, actor, case_id=case_id, payload=payload)


@router.post("/{case_id}/reopen", response_model=CaseDetailDTO)
def reopen_case(
    case_id: str,
    payload: CaseReopenRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
    svc: CaseService = Depends(_get_case_service),
) -> CaseDetailDTO:
    """Explicitly reopen a CLOSED case with mandatory reason."""
    return svc.reopen_case(db, actor, case_id=case_id, payload=payload)
