"""Persistence repository preserving immutable status, priority, and review history."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.guidance_models import (
    DataQualityIssueModel,
    EvidenceGapModel,
    GuidanceRecommendationModel,
    GuidanceRuleDefinitionModel,
    InconsistencyReviewHistoryModel,
    RecommendationStatusHistoryModel,
)
from app.guidance.contracts import (
    DataQualityItem,
    EvidenceGapItem,
    GuidanceRecommendationItem,
    refs_to_dicts,
)
from app.guidance.rules import GuidanceRuleSpec


class GuidanceRepository:
    """Case-scoped repository preserving recommendation history and conflicting sources."""

    @staticmethod
    def ensure_rule_catalog(session: Session, rules: list[GuidanceRuleSpec]) -> None:
        now = datetime.now(UTC)
        for r in rules:
            existing = session.get(GuidanceRuleDefinitionModel, (r.rule_id, r.rule_version))
            if existing is None:
                session.add(
                    GuidanceRuleDefinitionModel(
                        rule_id=r.rule_id,
                        rule_version=r.rule_version,
                        category=r.category,
                        title=r.title,
                        description=r.description,
                        default_priority=r.default_priority.value,
                        is_active=True,
                        updated_at=now,
                    )
                )
        session.flush()

    @staticmethod
    def sync_gaps(session: Session, case_id: str, gaps: list[EvidenceGapItem]) -> list[EvidenceGapModel]:  # noqa: E501
        now = datetime.now(UTC)
        existing_map = {
            row.gap_code: row
            for row in session.execute(
                select(EvidenceGapModel).where(EvidenceGapModel.case_id == case_id)
            )
            .scalars()
            .all()
        }
        active_codes = {g.gap_code for g in gaps}
        # Remove resolved gaps only (gaps table tracks currently open gaps; history stays in audit)
        for code, row in existing_map.items():
            if code not in active_codes:
                session.delete(row)

        stored: list[EvidenceGapModel] = []
        for g in gaps:
            refs_json = json.dumps(refs_to_dicts(g.source_references), default=str)
            row = existing_map.get(g.gap_code)
            if row is None:
                row = EvidenceGapModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    gap_code=g.gap_code,
                    rule_id=g.rule_id,
                    rule_version=g.rule_version,
                    title=g.title[:200],
                    description=g.description,
                    detection_reason=g.detection_reason,
                    severity=g.severity.value,
                    recommended_action=g.recommended_action,
                    limitations=g.limitations,
                    source_references_json=refs_json,
                    detected_at=now,
                )
                session.add(row)
            else:
                row.rule_id = g.rule_id
                row.rule_version = g.rule_version
                row.title = g.title[:200]
                row.description = g.description
                row.detection_reason = g.detection_reason
                row.severity = g.severity.value
                row.recommended_action = g.recommended_action
                row.limitations = g.limitations
                row.source_references_json = refs_json
                row.detected_at = now
            stored.append(row)
        session.flush()
        return stored

    @staticmethod
    def sync_data_quality(
        session: Session, case_id: str, issues: list[DataQualityItem]
    ) -> list[DataQualityIssueModel]:
        now = datetime.now(UTC)
        existing_map = {
            row.issue_key: row
            for row in session.execute(
                select(DataQualityIssueModel).where(DataQualityIssueModel.case_id == case_id)
            )
            .scalars()
            .all()
        }
        stored: list[DataQualityIssueModel] = []
        for item in issues:
            sources_json = json.dumps(item.conflicting_sources, default=str)
            row = existing_map.get(item.issue_key)
            if row is None:
                row = DataQualityIssueModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    issue_key=item.issue_key[:128],
                    issue_type=item.issue_type[:64],
                    severity=item.severity.value,
                    title=item.title[:200],
                    description=item.description,
                    conflicting_sources_json=sources_json,
                    limitations=item.limitations,
                    is_reviewed=False,
                    detected_at=now,
                )
                session.add(row)
            else:
                # Preserve previous review decision and audit history untouched.
                row.severity = item.severity.value
                row.title = item.title[:200]
                row.description = item.description
                row.conflicting_sources_json = sources_json
                row.limitations = item.limitations
            stored.append(row)
        session.flush()
        return list(existing_map.values()) if not issues else stored

    @staticmethod
    def sync_recommendations(
        session: Session,
        case_id: str,
        actor_id: str,
        items: list[GuidanceRecommendationItem],
    ) -> tuple[list[GuidanceRecommendationModel], list[GuidanceRecommendationModel]]:
        """Persist recommendations preserving user status/priority overrides and history."""
        now = datetime.now(UTC)
        existing_map = {
            row.recommendation_key: row
            for row in session.execute(
                select(GuidanceRecommendationModel).where(
                    GuidanceRecommendationModel.case_id == case_id
                )
            )
            .scalars()
            .all()
        }

        newly_created: list[GuidanceRecommendationModel] = []
        for item in items:
            refs_json = json.dumps(refs_to_dicts(item.source_references), default=str)
            steps_json = json.dumps(item.suggested_steps)
            row = existing_map.get(item.recommendation_key)
            if row is None:
                row = GuidanceRecommendationModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    recommendation_key=item.recommendation_key[:128],
                    rule_id=item.rule_id,
                    rule_version=item.rule_version,
                    title=item.title[:200],
                    description=item.description,
                    triggering_observation=item.triggering_observation,
                    reason=item.reason,
                    source_references_json=refs_json,
                    suggested_steps_json=steps_json,
                    priority=item.priority.value,
                    priority_reason=item.priority_reason[:512],
                    limitations=item.limitations,
                    status="NEW",
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
                session.flush()
                session.add(
                    RecommendationStatusHistoryModel(
                        id=str(uuid.uuid4()),
                        case_id=case_id,
                        recommendation_id=row.id,
                        actor_id=actor_id,
                        event_kind="GENERATED",
                        previous_status=None,
                        new_status="NEW",
                        previous_priority=None,
                        new_priority=item.priority.value,
                        explanation=item.priority_reason[:512],
                        created_at=now,
                    )
                )
                newly_created.append(row)
                existing_map[item.recommendation_key] = row
            else:
                # Preserve existing review status & any manual IO priority adjustment.
                has_manual_prio = session.execute(
                    select(RecommendationStatusHistoryModel.id)
                    .where(
                        RecommendationStatusHistoryModel.recommendation_id == row.id,
                        RecommendationStatusHistoryModel.event_kind == "PRIORITY_CHANGED",
                    )
                    .limit(1)
                ).scalar_one_or_none()
                row.rule_id = item.rule_id
                row.rule_version = item.rule_version
                row.title = item.title[:200]
                row.description = item.description
                row.triggering_observation = item.triggering_observation
                row.reason = item.reason
                row.source_references_json = refs_json
                row.suggested_steps_json = steps_json
                row.limitations = item.limitations
                if has_manual_prio is None:
                    row.priority = item.priority.value
                    row.priority_reason = item.priority_reason[:512]
                row.updated_at = now
        session.flush()

        all_rows = (
            session.execute(
                select(GuidanceRecommendationModel)
                .where(GuidanceRecommendationModel.case_id == case_id)
                .order_by(GuidanceRecommendationModel.created_at.desc())
            )
            .scalars()
            .all()
        )
        return list(all_rows), newly_created

    @staticmethod
    def list_gaps(session: Session, case_id: str) -> list[EvidenceGapModel]:
        return list(
            session.execute(
                select(EvidenceGapModel).where(EvidenceGapModel.case_id == case_id)
            )
            .scalars()
            .all()
        )

    @staticmethod
    def list_data_quality(session: Session, case_id: str) -> list[DataQualityIssueModel]:
        return list(
            session.execute(
                select(DataQualityIssueModel)
                .where(DataQualityIssueModel.case_id == case_id)
                .order_by(DataQualityIssueModel.is_reviewed.asc())
            )
            .scalars()
            .all()
        )

    @staticmethod
    def list_recommendations(session: Session, case_id: str) -> list[GuidanceRecommendationModel]:
        return list(
            session.execute(
                select(GuidanceRecommendationModel)
                .where(GuidanceRecommendationModel.case_id == case_id)
                .order_by(GuidanceRecommendationModel.created_at.desc())
            )
            .scalars()
            .all()
        )

    @staticmethod
    def get_recommendation_with_history(
        session: Session, case_id: str, recommendation_id: str
    ) -> tuple[GuidanceRecommendationModel | None, list[RecommendationStatusHistoryModel]]:
        rec = session.execute(
            select(GuidanceRecommendationModel).where(
                GuidanceRecommendationModel.id == recommendation_id,
                GuidanceRecommendationModel.case_id == case_id,
            )
        ).scalar_one_or_none()
        if rec is None:
            return None, []
        hist = (
            session.execute(
                select(RecommendationStatusHistoryModel)
                .where(
                    RecommendationStatusHistoryModel.recommendation_id == rec.id,
                    RecommendationStatusHistoryModel.case_id == case_id,
                )
                .order_by(RecommendationStatusHistoryModel.created_at.asc())
            )
            .scalars()
            .all()
        )
        return rec, list(hist)

    @staticmethod
    def record_inconsistency_review(
        session: Session,
        *,
        case_id: str,
        issue: DataQualityIssueModel,
        actor_id: str,
        decision: str,
        notes: str | None,
    ) -> DataQualityIssueModel:
        now = datetime.now(UTC)
        issue.is_reviewed = True
        issue.reviewed_by_id = actor_id
        issue.reviewed_at = now
        issue.review_notes = notes[:512] if notes else None
        session.add(
            InconsistencyReviewHistoryModel(
                id=str(uuid.uuid4()),
                case_id=case_id,
                issue_id=issue.id,
                actor_id=actor_id,
                decision=decision,
                notes=notes[:512] if notes else None,
                created_at=now,
            )
        )
        session.flush()
        return issue
