"""Explainable Investigation Guidance Service coordinating authorization, assessment & audit."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases.authorization import CaseAuthorizationService
from app.database.guidance_models import (
    DataQualityIssueModel,
    EvidenceGapModel,
    GuidanceRecommendationModel,
    RecommendationStatusHistoryModel,
)
from app.exceptions import ConflictAppError, NotFoundAppError
from app.guidance.completeness import CaseCompletenessAssessor
from app.guidance.contracts import CaseCompletenessReport, GuidanceQuestionType
from app.guidance.data_quality import DataQualityService
from app.guidance.gaps import EvidenceGapDetector
from app.guidance.questions import DeterministicQuestionHandler
from app.guidance.recommendations import RecommendationGenerator
from app.guidance.repository import GuidanceRepository
from app.guidance.rules import GuidanceRuleRegistry
from app.schemas.analysis import AnalysisSourceRefDTO
from app.schemas.guidance import (
    CaseCompletenessDTO,
    DataQualityIssueDTO,
    EvidenceGapDTO,
    GuidanceOverviewResponse,
    GuidanceQuestionResponse,
    GuidanceRecommendationDTO,
    RecommendationDetailResponse,
    RecommendationHistoryDTO,
)
from app.security import ActorContext, AuthorizationService, Permission

_STATUS_TO_AUDIT = {
    "REVIEWED": "GUIDANCE_RECOMMENDATION_VIEWED",
    "ACCEPTED": "GUIDANCE_RECOMMENDATION_ACCEPTED",
    "DISMISSED": "GUIDANCE_RECOMMENDATION_DISMISSED",
    "COMPLETED": "GUIDANCE_RECOMMENDATION_COMPLETED",
}


class GuidanceService:
    """Backend service boundary for explainable investigation guidance."""

    def __init__(
        self,
        *,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)
        self._rules = GuidanceRuleRegistry()
        self._generator = RecommendationGenerator(self._rules)

    def _authorize_io_guidance(self, session: Session, actor: ActorContext, case_id: str):
        self._authz.authorize(session, actor, Permission.INVESTIGATION_GUIDANCE)
        return self._case_authz.authorize_case_access(session, actor, case_id)

    def run_assessment(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        *,
        focus_question: GuidanceQuestionType | None = None,
    ) -> GuidanceOverviewResponse:
        """Run deterministic completeness, gaps, DQ/contradictions, and recommendations."""
        case_row = self._authorize_io_guidance(session, actor, case_id)
        self._audit.record(
            session,
            AuditEventInput(
                event_type="GUIDANCE_ASSESSMENT_STARTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "focus_question": focus_question.value if focus_question else None,
                },
            ),
        )

        GuidanceRepository.ensure_rule_catalog(session, self._rules.list_rules())
        completeness = CaseCompletenessAssessor.assess(session, case_row.id)
        gaps = EvidenceGapDetector.detect(
            session, case_row.id, case_row.crime_number, completeness
        )
        dq_issues = DataQualityService.assess(session, case_row.id, case_row.crime_number)
        recs = self._generator.generate(
            session,
            case_id=case_row.id,
            completeness=completeness,
            gaps=gaps,
            dq_issues=dq_issues,
            focus_question=focus_question,
        )

        stored_gaps = GuidanceRepository.sync_gaps(session, case_row.id, gaps)
        stored_dq = GuidanceRepository.sync_data_quality(session, case_row.id, dq_issues)
        all_recs, newly_created = GuidanceRepository.sync_recommendations(
            session, case_row.id, actor.user_id, recs
        )

        for created_rec in newly_created:
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="GUIDANCE_RECOMMENDATION_GENERATED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "recommendation_id": created_rec.id,
                        "rule_id": created_rec.rule_id,
                        "priority": created_rec.priority,
                    },
                ),
            )

        self._audit.record(
            session,
            AuditEventInput(
                event_type="GUIDANCE_ASSESSMENT_COMPLETED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "gaps_count": len(stored_gaps),
                    "data_quality_count": len(stored_dq),
                    "recommendations_count": len(all_recs),
                },
            ),
        )
        session.commit()

        return GuidanceOverviewResponse(
            completeness=self._completeness_to_dto(completeness),
            gaps=[self._gap_to_dto(g) for g in stored_gaps],
            data_quality_issues=[self._dq_to_dto(d) for d in stored_dq],
            recommendations=[self._rec_to_dto(r) for r in all_recs],
        )

    def get_overview(
        self, session: Session, actor: ActorContext, case_id: str
    ) -> GuidanceOverviewResponse:
        """Return live completeness + persisted gaps, data-quality issues, and recommendations."""
        case_row = self._authorize_io_guidance(session, actor, case_id)
        completeness = CaseCompletenessAssessor.assess(session, case_row.id)
        gaps = GuidanceRepository.list_gaps(session, case_row.id)
        dq_issues = GuidanceRepository.list_data_quality(session, case_row.id)
        recs = GuidanceRepository.list_recommendations(session, case_row.id)
        return GuidanceOverviewResponse(
            completeness=self._completeness_to_dto(completeness),
            gaps=[self._gap_to_dto(g) for g in gaps],
            data_quality_issues=[self._dq_to_dto(d) for d in dq_issues],
            recommendations=[self._rec_to_dto(r) for r in recs],
        )

    def get_recommendation_detail(
        self, session: Session, actor: ActorContext, case_id: str, recommendation_id: str
    ) -> RecommendationDetailResponse:
        case_row = self._authorize_io_guidance(session, actor, case_id)
        rec, hist = GuidanceRepository.get_recommendation_with_history(
            session, case_row.id, recommendation_id
        )
        if rec is None:
            raise NotFoundAppError(
                error_code="RECOMMENDATION_NOT_FOUND",
                message="Authorized guidance recommendation was not found.",
            )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="GUIDANCE_RECOMMENDATION_VIEWED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "recommendation_id": rec.id},
            ),
        )
        session.commit()
        return RecommendationDetailResponse(
            recommendation=self._rec_to_dto(rec),
            history=[self._history_to_dto(h) for h in hist],
        )

    def update_recommendation_status(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        recommendation_id: str,
        *,
        new_status: str,
        explanation: str | None = None,
    ) -> RecommendationDetailResponse:
        case_row = self._authorize_io_guidance(session, actor, case_id)
        rec, _ = GuidanceRepository.get_recommendation_with_history(
            session, case_row.id, recommendation_id
        )
        if rec is None:
            raise NotFoundAppError(
                error_code="RECOMMENDATION_NOT_FOUND",
                message="Authorized guidance recommendation was not found.",
            )
        if rec.status == "COMPLETED" and new_status == "NEW":
            raise ConflictAppError(
                error_code="INVALID_STATUS_TRANSITION",
                message="Completed recommendations cannot revert to NEW.",
            )

        now = datetime.now(UTC)
        prev_status = rec.status
        rec.status = new_status
        rec.updated_at = now
        session.add(
            RecommendationStatusHistoryModel(
                id=str(uuid.uuid4()),
                case_id=case_row.id,
                recommendation_id=rec.id,
                actor_id=actor.user_id,
                event_kind="STATUS_CHANGED",
                previous_status=prev_status,
                new_status=new_status,
                previous_priority=rec.priority,
                new_priority=rec.priority,
                explanation=explanation.strip()[:512] if explanation else None,
                created_at=now,
            )
        )
        audit_type = _STATUS_TO_AUDIT.get(new_status, "GUIDANCE_RECOMMENDATION_REVIEWED")
        self._audit.record(
            session,
            AuditEventInput(
                event_type=audit_type,
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "recommendation_id": rec.id,
                    "previous_status": prev_status,
                    "new_status": new_status,
                },
            ),
        )
        if explanation and explanation.strip():
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="GUIDANCE_EXPLANATION_ADDED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={"case_id": case_row.id, "recommendation_id": rec.id},
                ),
            )
        session.commit()
        _, hist = GuidanceRepository.get_recommendation_with_history(
            session, case_row.id, rec.id
        )
        return RecommendationDetailResponse(
            recommendation=self._rec_to_dto(rec),
            history=[self._history_to_dto(h) for h in hist],
        )

    def update_recommendation_priority(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        recommendation_id: str,
        *,
        new_priority: str,
        explanation: str,
    ) -> RecommendationDetailResponse:
        case_row = self._authorize_io_guidance(session, actor, case_id)
        rec, _ = GuidanceRepository.get_recommendation_with_history(
            session, case_row.id, recommendation_id
        )
        if rec is None:
            raise NotFoundAppError(
                error_code="RECOMMENDATION_NOT_FOUND",
                message="Authorized guidance recommendation was not found.",
            )
        now = datetime.now(UTC)
        prev_prio = rec.priority
        clean_expl = explanation.strip()[:512]
        rec.priority = new_priority
        rec.priority_reason = f"IO adjustment ({new_priority}): {clean_expl}"[:512]
        rec.updated_at = now
        session.add(
            RecommendationStatusHistoryModel(
                id=str(uuid.uuid4()),
                case_id=case_row.id,
                recommendation_id=rec.id,
                actor_id=actor.user_id,
                event_kind="PRIORITY_CHANGED",
                previous_status=rec.status,
                new_status=rec.status,
                previous_priority=prev_prio,
                new_priority=new_priority,
                explanation=clean_expl,
                created_at=now,
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="GUIDANCE_PRIORITY_CHANGED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "recommendation_id": rec.id,
                    "previous_priority": prev_prio,
                    "new_priority": new_priority,
                },
            ),
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="GUIDANCE_EXPLANATION_ADDED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "recommendation_id": rec.id},
            ),
        )
        session.commit()
        _, hist = GuidanceRepository.get_recommendation_with_history(
            session, case_row.id, rec.id
        )
        return RecommendationDetailResponse(
            recommendation=self._rec_to_dto(rec),
            history=[self._history_to_dto(h) for h in hist],
        )

    def review_inconsistency(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        issue_id: str,
        *,
        decision: str,
        notes: str | None = None,
    ) -> DataQualityIssueDTO:
        case_row = self._authorize_io_guidance(session, actor, case_id)
        issue = session.execute(
            select(DataQualityIssueModel).where(
                DataQualityIssueModel.id == issue_id,
                DataQualityIssueModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if issue is None:
            raise NotFoundAppError(
                error_code="DATA_QUALITY_ISSUE_NOT_FOUND",
                message="Authorized data-quality issue was not found.",
            )
        GuidanceRepository.record_inconsistency_review(
            session,
            case_id=case_row.id,
            issue=issue,
            actor_id=actor.user_id,
            decision=decision,
            notes=notes,
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="GUIDANCE_INCONSISTENCY_REVIEWED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "issue_id": issue.id,
                    "decision": decision,
                },
            ),
        )
        session.commit()
        return self._dq_to_dto(issue)

    def answer_question(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        *,
        question_type: GuidanceQuestionType | None = None,
        question_text: str | None = None,
    ) -> GuidanceQuestionResponse:
        case_row = self._authorize_io_guidance(session, actor, case_id)
        resolved = DeterministicQuestionHandler.resolve_question_type(question_type, question_text)
        completeness = CaseCompletenessAssessor.assess(session, case_row.id)
        gaps = EvidenceGapDetector.detect(
            session, case_row.id, case_row.crime_number, completeness
        )
        dq_issues = DataQualityService.assess(session, case_row.id, case_row.crime_number)
        recs = self._generator.generate(
            session,
            case_id=case_row.id,
            completeness=completeness,
            gaps=gaps,
            dq_issues=dq_issues,
            focus_question=resolved,
        )
        ans = DeterministicQuestionHandler.answer(
            qtype=resolved,
            raw_question=question_text,
            completeness=completeness,
            gaps=gaps,
            dq_issues=dq_issues,
            recommendations=recs,
        )
        return GuidanceQuestionResponse(
            supported=ans.supported,
            question_key=ans.question_key,
            headline=ans.headline,
            answer_points=ans.answer_points,
            related_items=ans.related_items,
            limitations=ans.limitations,
        )

    @staticmethod
    def _completeness_to_dto(rep: CaseCompletenessReport) -> CaseCompletenessDTO:
        return CaseCompletenessDTO(
            case_id=rep.case_id,
            available_categories=rep.available_categories,
            missing_categories=rep.missing_categories,
            total_inventoried_files=rep.total_inventoried_files,
            unprocessed_files_count=rep.unprocessed_files_count,
            files_needing_ocr_count=rep.files_needing_ocr_count,
            integrity_warnings_count=rep.integrity_warnings_count,
            cdr_count=rep.cdr_count,
            ipdr_count=rep.ipdr_count,
            caf_count=rep.caf_count,
            bank_count=rep.bank_count,
            rejected_records_count=rep.rejected_records_count,
            unconfirmed_mappings_count=rep.unconfirmed_mappings_count,
            ocr_total_pages=rep.ocr_total_pages,
            ocr_low_confidence_pages=rep.ocr_low_confidence_pages,
            ocr_unreviewed_pages=rep.ocr_unreviewed_pages,
            completed_analysis_jobs=rep.completed_analysis_jobs,
            data_quality_warnings=rep.data_quality_warnings,
            assessment_criteria=rep.assessment_criteria,
            limitations=rep.limitations,
        )

    @staticmethod
    def _gap_to_dto(g: EvidenceGapModel) -> EvidenceGapDTO:
        refs = [
            AnalysisSourceRefDTO.model_validate(r)
            for r in json.loads(g.source_references_json or "[]")
        ]
        return EvidenceGapDTO(
            id=g.id,
            case_id=g.case_id,
            gap_code=g.gap_code,
            rule_id=g.rule_id,
            rule_version=g.rule_version,
            title=g.title,
            description=g.description,
            detection_reason=g.detection_reason,
            severity=g.severity,  # type: ignore[arg-type]
            recommended_action=g.recommended_action,
            limitations=g.limitations,
            source_references=refs,
            detected_at=g.detected_at,
        )

    @staticmethod
    def _dq_to_dto(d: DataQualityIssueModel) -> DataQualityIssueDTO:
        return DataQualityIssueDTO(
            id=d.id,
            case_id=d.case_id,
            issue_key=d.issue_key,
            issue_type=d.issue_type,
            severity=d.severity,  # type: ignore[arg-type]
            title=d.title,
            description=d.description,
            conflicting_sources=json.loads(d.conflicting_sources_json or "[]"),
            limitations=d.limitations,
            is_reviewed=d.is_reviewed,
            reviewed_by_id=d.reviewed_by_id,
            reviewed_at=d.reviewed_at,
            review_notes=d.review_notes,
            detected_at=d.detected_at,
        )

    @staticmethod
    def _rec_to_dto(r: GuidanceRecommendationModel) -> GuidanceRecommendationDTO:
        refs = [
            AnalysisSourceRefDTO.model_validate(item)
            for item in json.loads(r.source_references_json or "[]")
        ]
        return GuidanceRecommendationDTO(
            id=r.id,
            case_id=r.case_id,
            recommendation_key=r.recommendation_key,
            rule_id=r.rule_id,
            rule_version=r.rule_version,
            title=r.title,
            description=r.description,
            triggering_observation=r.triggering_observation,
            reason=r.reason,
            source_references=refs,
            suggested_steps=json.loads(r.suggested_steps_json or "[]"),
            priority=r.priority,  # type: ignore[arg-type]
            priority_reason=r.priority_reason,
            limitations=r.limitations,
            status=r.status,  # type: ignore[arg-type]
            created_at=r.created_at,
            updated_at=r.updated_at,
        )

    @staticmethod
    def _history_to_dto(h: RecommendationStatusHistoryModel) -> RecommendationHistoryDTO:
        return RecommendationHistoryDTO(
            id=h.id,
            recommendation_id=h.recommendation_id,
            actor_id=h.actor_id,
            event_kind=h.event_kind,
            previous_status=h.previous_status,
            new_status=h.new_status,
            previous_priority=h.previous_priority,
            new_priority=h.new_priority,
            explanation=h.explanation,
            created_at=h.created_at,
        )
