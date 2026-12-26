"""SQLAlchemy ORM models for Deterministic Investigation Analysis Jobs & Provenanced Findings."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class AnalysisJobModel(Base):
    """Case-scoped (or authorized-IO cross-case anchored) deterministic analysis job."""

    __tablename__ = "analysis_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_analysis_job_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_analysis_job_id_case"),
        Index("ix_analysis_job_case_created", "case_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    initiated_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    analysis_type: Mapped[str] = mapped_column(String(64), nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED")
    parameters_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    parameters_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_input_records: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warnings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AnalysisResultModel(Base):
    """Persisted neutral analysis finding carrying reproducible parameters & source provenance."""

    __tablename__ = "analysis_results"
    __table_args__ = (
        CheckConstraint(
            "finding_category IN ('OBSERVED_FACT', 'CALCULATED_STATISTIC', "
            "'POTENTIAL_INDICATOR', 'DATA_INCONSISTENCY', 'INSUFFICIENT_DATA')",
            name="ck_analysis_finding_cat_valid",
        ),
        UniqueConstraint(
            "job_id",
            "analysis_type",
            "result_key",
            name="uq_analysis_job_type_key",
        ),
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["analysis_jobs.id", "analysis_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_analysis_res_job_same_case",
        ),
        Index("ix_analysis_res_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    analysis_type: Mapped[str] = mapped_column(String(64), nullable=False)
    result_key: Mapped[str] = mapped_column(String(128), nullable=False, default="primary")
    algorithm_version: Mapped[str] = mapped_column(String(32), nullable=False)
    finding_category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    method_description: Mapped[str] = mapped_column(Text, nullable=False)
    parameters_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result_payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    limitations: Mapped[str] = mapped_column(Text, nullable=False)
    data_quality_note: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_references_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    input_record_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    executed_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    executed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
