"""FastAPI routes for Explainable Investigation Guidance, Gaps & Data Quality."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_permission
from app.database import get_db_session
from app.guidance import GuidanceQuestionType, GuidanceService
from app.schemas.guidance import (
    AskGuidanceQuestionRequest,
    DataQualityIssueDTO,
    GuidanceOverviewResponse,
    GuidanceQuestionResponse,
    RecommendationDetailResponse,
    ReviewInconsistencyRequest,
    RunGuidanceAssessmentRequest,
    UpdateRecommendationPriorityRequest,
    UpdateRecommendationStatusRequest,
)
from app.security import ActorContext, Permission

router = APIRouter(tags=["investigation-guidance"])


def _get_guidance_service(request: Request) -> GuidanceService:
    svc = getattr(request.app.state, "guidance_service", None)
    if svc is None:
        svc = GuidanceService()
        request.app.state.guidance_service = svc
    return svc


@router.post(
    "/cases/{case_id}/guidance/assess",
    response_model=GuidanceOverviewResponse,
    status_code=201,
)
def run_guidance_assessment(
    case_id: str,
    payload: RunGuidanceAssessmentRequest,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> GuidanceOverviewResponse:
    """Assess completeness, gaps, data-quality contradictions & prioritized recommendations."""
    qtype = GuidanceQuestionType(payload.focus_question) if payload.focus_question else None
    return svc.run_assessment(session, actor, case_id, focus_question=qtype)


@router.get("/cases/{case_id}/guidance/overview", response_model=GuidanceOverviewResponse)
def get_guidance_overview(
    case_id: str,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> GuidanceOverviewResponse:
    """Retrieve case completeness plus latest gaps, data-quality issues, & recommendations."""
    return svc.get_overview(session, actor, case_id)


@router.get(
    "/cases/{case_id}/guidance/recommendations/{recommendation_id}",
    response_model=RecommendationDetailResponse,
)
def get_recommendation_detail(
    case_id: str,
    recommendation_id: str,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> RecommendationDetailResponse:
    """Retrieve one recommendation and its immutable status/priority change history."""
    return svc.get_recommendation_detail(session, actor, case_id, recommendation_id)


@router.patch(
    "/cases/{case_id}/guidance/recommendations/{recommendation_id}/status",
    response_model=RecommendationDetailResponse,
)
def update_recommendation_status(
    case_id: str,
    recommendation_id: str,
    payload: UpdateRecommendationStatusRequest,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> RecommendationDetailResponse:
    """Transition recommendation status (REVIEWED/ACCEPTED/DISMISSED/COMPLETED)."""
    return svc.update_recommendation_status(
        session,
        actor,
        case_id,
        recommendation_id,
        new_status=payload.status,
        explanation=payload.explanation,
    )


@router.patch(
    "/cases/{case_id}/guidance/recommendations/{recommendation_id}/priority",
    response_model=RecommendationDetailResponse,
)
def update_recommendation_priority(
    case_id: str,
    recommendation_id: str,
    payload: UpdateRecommendationPriorityRequest,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> RecommendationDetailResponse:
    """Allow IO priority override with mandatory audit explanation."""
    return svc.update_recommendation_priority(
        session,
        actor,
        case_id,
        recommendation_id,
        new_priority=payload.priority,
        explanation=payload.explanation,
    )


@router.patch(
    "/cases/{case_id}/guidance/inconsistencies/{issue_id}/review",
    response_model=DataQualityIssueDTO,
)
def review_inconsistency(
    case_id: str,
    issue_id: str,
    payload: ReviewInconsistencyRequest,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> DataQualityIssueDTO:
    """Record IO verification decision for a contradiction without modifying original records."""
    return svc.review_inconsistency(
        session,
        actor,
        case_id,
        issue_id,
        decision=payload.decision,
        notes=payload.notes,
    )


@router.post("/cases/{case_id}/guidance/questions", response_model=GuidanceQuestionResponse)
def ask_guidance_question(
    case_id: str,
    payload: AskGuidanceQuestionRequest,
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_GUIDANCE)),
    session: Session = Depends(get_db_session),
    svc: GuidanceService = Depends(_get_guidance_service),
) -> GuidanceQuestionResponse:
    """Answer structured deterministic investigation questions without inventing answers."""
    qtype = GuidanceQuestionType(payload.question_type) if payload.question_type else None
    return svc.answer_question(
        session,
        actor,
        case_id,
        question_type=qtype,
        question_text=payload.question_text,
    )
