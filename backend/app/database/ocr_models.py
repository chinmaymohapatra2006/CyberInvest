"""SQLAlchemy ORM models for Local Offline OCR Jobs, Page Results, Configs & Review Versions.

All case-scoped tables enforce composite foreign keys to evidence_files(id, case_id)
and ocr_jobs(id, case_id) so OCR output can never leak across case boundaries.
Every extracted page retains original evidence provenance and is labeled
'PROCESSED EXTRACT (OCR)'. Previous OCR runs and reviewed versions are preserved.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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


class OcrEngineConfigModel(Base):
    """Observed offline OCR engine capability snapshot."""

    __tablename__ = "ocr_engine_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    engine_name: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    engine_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    license_name: Mapped[str] = mapped_column(String(64), nullable=False, default="Apache-2.0")
    low_confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=65.0)
    default_dpi: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class OcrLanguageConfigModel(Base):
    """Tracked OCR language pack availability (eng, tam, eng+tam, tam+eng)."""

    __tablename__ = "ocr_language_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    language_code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(128), nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status_detail: Mapped[str | None] = mapped_column(String(512), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class OcrJobModel(Base):
    """Case-scoped offline OCR execution job."""

    __tablename__ = "ocr_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_ocr_job_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_ocr_job_id_case"),
        Index("ix_ocr_job_case_created", "case_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    initiated_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED")
    ocr_engine_name: Mapped[str] = mapped_column(String(32), nullable=False, default="tesseract")
    ocr_engine_version: Mapped[str] = mapped_column(String(64), nullable=False)
    requested_languages: Mapped[str] = mapped_column(String(32), nullable=False)
    low_confidence_threshold: Mapped[float] = mapped_column(Float, nullable=False, default=65.0)
    preprocessing_options_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    requested_file_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")

    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    low_confidence_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OcrPageResultModel(Base):
    """Page-level OCR output preserving original provenance and review state."""

    __tablename__ = "ocr_page_results"
    __table_args__ = (
        CheckConstraint(
            "processing_status IN ('COMPLETED', 'FAILED', 'CANCELLED', 'UNSUPPORTED')",
            name="ck_ocr_page_status_valid",
        ),
        CheckConstraint(
            "review_status IN ('UNREVIEWED', 'PENDING_REVIEW', 'ACCEPTED', 'REJECTED')",
            name="ck_ocr_page_review_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_ocr_page_id_case"),
        UniqueConstraint(
            "job_id",
            "evidence_file_id",
            "page_number",
            name="uq_ocr_job_file_page",
        ),
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["ocr_jobs.id", "ocr_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_ocr_page_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ocr_page_file_same_case",
        ),
        Index("ix_ocr_page_case_job", "case_id", "job_id"),
        Index("ix_ocr_page_case_file", "case_id", "evidence_file_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)

    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)

    ocr_engine_name: Mapped[str] = mapped_column(String(32), nullable=False)
    ocr_engine_version: Mapped[str] = mapped_column(String(64), nullable=False)
    language_config: Mapped[str] = mapped_column(String(32), nullable=False)
    preprocessing_applied_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    output_label: Mapped[str] = mapped_column(
        String(64), nullable=False, default="PROCESSED EXTRACT (OCR)"
    )

    extracted_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_low_confidence: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    processing_status: Mapped[str] = mapped_column(String(24), nullable=False)
    warning_detail: Mapped[str | None] = mapped_column(String(512), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(512), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    review_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="PENDING_REVIEW"
    )
    reviewed_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)


class OcrReviewedVersionModel(Base):
    """Immutable IO-reviewed/corrected OCR text versions (never overwrites original OCR)."""

    __tablename__ = "ocr_reviewed_versions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('ACCEPTED', 'REJECTED', 'CORRECTED')",
            name="ck_ocr_rev_decision_valid",
        ),
        UniqueConstraint(
            "ocr_page_result_id",
            "version_number",
            name="uq_ocr_rev_page_version",
        ),
        ForeignKeyConstraint(
            ["ocr_page_result_id", "case_id"],
            ["ocr_page_results.id", "ocr_page_results.case_id"],
            ondelete="CASCADE",
            name="fk_ocr_rev_page_same_case",
        ),
        Index("ix_ocr_rev_case_page", "case_id", "ocr_page_result_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    ocr_page_result_id: Mapped[str] = mapped_column(String(36), nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    decision: Mapped[str] = mapped_column(String(24), nullable=False)
    reviewed_text: Mapped[str] = mapped_column(Text, nullable=False)
    review_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    original_confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class OcrProcessingWarningModel(Base):
    """Per-job, per-file, and per-page OCR warnings or failures."""

    __tablename__ = "ocr_processing_warnings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["ocr_jobs.id", "ocr_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_ocr_warn_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ocr_warn_file_same_case",
        ),
        Index("ix_ocr_warn_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    warning_code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
