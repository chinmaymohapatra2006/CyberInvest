"""SQLAlchemy ORM models for Explainable Investigation Guidance, Gaps & Data Quality."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class GuidanceRuleDefinitionModel(Base):
    """Versioned catalog of approved deterministic guidance and gap rules."""

    __tablename__ = "guidance_rule_definitions"

    rule_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    rule_version: Mapped[str] = mapped_column(String(32), primary_key=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    default_priority: Mapped[str] = mapped_column(String(16), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class EvidenceGapModel(Base):
    """Case-scoped detected evidence gap with verification steps and limitations."""

    __tablename__ = "guidance_evidence_gaps"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_guidance_gap_severity_valid",
        ),
        UniqueConstraint("case_id", "gap_code", name="uq_guidance_gap_case_code"),
        Index("ix_guidance_gap_case_sev", "case_id", "severity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    gap_code: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    detection_reason: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    recommended_action: Mapped[str] = mapped_column(Text, nullable=False)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    source_references_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class DataQualityIssueModel(Base):
    """Case-scoped data-quality issue or cross-record contradiction (preserves sources)."""

    __tablename__ = "guidance_data_quality_issues"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_guidance_dq_severity_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_guidance_dq_id_case"),
        UniqueConstraint("case_id", "issue_key", name="uq_guidance_dq_case_key"),
        Index("ix_guidance_dq_case_reviewed", "case_id", "is_reviewed"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    issue_key: Mapped[str] = mapped_column(String(128), nullable=False)
    issue_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    conflicting_sources_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    is_reviewed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    reviewed_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class InconsistencyReviewHistoryModel(Base):
    """Append-only review ledger for IO inconsistency verification decisions."""

    __tablename__ = "guidance_inconsistency_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["issue_id", "case_id"],
            ["guidance_data_quality_issues.id", "guidance_data_quality_issues.case_id"],
            ondelete="CASCADE",
            name="fk_guidance_dq_rev_same_case",
        ),
        Index("ix_guidance_dq_rev_issue", "case_id", "issue_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    issue_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class GuidanceRecommendationModel(Base):
    """Case-scoped explainable next-step verification recommendation."""

    __tablename__ = "guidance_recommendations"
    __table_args__ = (
        CheckConstraint(
            "priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_guidance_rec_priority_valid",
        ),
        CheckConstraint(
            "status IN ('NEW', 'REVIEWED', 'ACCEPTED', 'DISMISSED', 'COMPLETED')",
            name="ck_guidance_rec_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_guidance_rec_id_case"),
        UniqueConstraint("case_id", "recommendation_key", name="uq_guidance_rec_case_key"),
        Index("ix_guidance_rec_case_status_prio", "case_id", "status", "priority"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    recommendation_key: Mapped[str] = mapped_column(String(128), nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rule_version: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    triggering_observation: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    source_references_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    suggested_steps_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    priority_reason: Mapped[str] = mapped_column(String(512), nullable=False)
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="NEW")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class RecommendationStatusHistoryModel(Base):
    """Immutable append-only history of IO recommendation status & priority changes."""

    __tablename__ = "guidance_recommendation_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["recommendation_id", "case_id"],
            ["guidance_recommendations.id", "guidance_recommendations.case_id"],
            ondelete="CASCADE",
            name="fk_guidance_hist_rec_same_case",
        ),
        Index("ix_guidance_hist_rec_time", "case_id", "recommendation_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    recommendation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    previous_priority: Mapped[str | None] = mapped_column(String(16), nullable=True)
    new_priority: Mapped[str | None] = mapped_column(String(16), nullable=True)
    explanation: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
