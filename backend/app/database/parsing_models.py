"""SQLAlchemy ORM models for Evidence Parsing, Column Mapping, Provenance & Rejected Records.

All tables enforce strict case scoping via case_id and composite foreign keys
to evidence_files(id, case_id) and evidence_processing_jobs(id, case_id).
Previous processing runs are preserved; reprocessing creates new job IDs.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class ProcessingJobModel(Base):
    """Tracks bounded evidence parsing jobs per case."""

    __tablename__ = "evidence_processing_jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_proc_job_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_proc_job_id_case"),
        Index("ix_proc_job_case_created", "case_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    initiated_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED")
    total_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_rows_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_with_warnings_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    needs_review_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ColumnMappingModel(Base):
    """Saved, versioned column mapping configuration scoped to a single case & file."""

    __tablename__ = "evidence_column_mappings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_col_map_file_same_case",
        ),
        Index("ix_col_map_case_file_ver", "case_id", "evidence_file_id", "mapping_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    mapping_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    header_row_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    detected_headers_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    mappings_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    confidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    ambiguous_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    is_confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    confirmed_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class ProcessingFileSummaryModel(Base):
    """Per-file outcome summary within a processing job."""

    __tablename__ = "evidence_processing_file_summaries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'REQUIRES_OCR', 'FAILED', 'CANCELLED')",
            name="ck_proc_file_status_valid",
        ),
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_proc_file_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_proc_file_ev_same_case",
        ),
        UniqueConstraint("job_id", "evidence_file_id", name="uq_proc_file_job_ev"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    mapping_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    mapping_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED")
    integrity_verified_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    rows_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    needs_review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    message: Mapped[str | None] = mapped_column(String(512), nullable=True)


class ParsedCdrRecordModel(Base):
    """Normalized CDR record with full source provenance."""

    __tablename__ = "parsed_cdr_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_cdr_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_cdr_file_same_case",
        ),
        Index("ix_cdr_case_job", "case_id", "job_id"),
        Index("ix_cdr_case_calling", "case_id", "calling_number_norm"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    validation_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extra_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    calling_number_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    calling_number_norm: Mapped[str | None] = mapped_column(String(32), nullable=True)
    called_number_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    called_number_norm: Mapped[str | None] = mapped_column(String(32), nullable=True)
    call_date_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    call_time_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    call_timestamp_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    call_timestamp_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    call_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    imei: Mapped[str | None] = mapped_column(String(32), nullable=True)
    imsi: Mapped[str | None] = mapped_column(String(32), nullable=True)
    cell_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tower_location: Mapped[str | None] = mapped_column(String(256), nullable=True)


class ParsedIpdrRecordModel(Base):
    """Normalized IPDR record with full source provenance."""

    __tablename__ = "parsed_ipdr_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_ipdr_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ipdr_file_same_case",
        ),
        Index("ix_ipdr_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    validation_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extra_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    source_ip_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_ip_norm: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_ip_scope: Mapped[str | None] = mapped_column(String(16), nullable=True)
    destination_ip_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    destination_ip_norm: Mapped[str | None] = mapped_column(String(64), nullable=True)
    destination_ip_scope: Mapped[str | None] = mapped_column(String(16), nullable=True)
    source_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    destination_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    protocol: Mapped[str | None] = mapped_column(String(32), nullable=True)
    session_start_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    session_start_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    session_end_raw: Mapped[str | None] = mapped_column(String(128), nullable=True)
    session_end_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    session_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    data_volume_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    public_ip_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    public_ip_norm: Mapped[str | None] = mapped_column(String(64), nullable=True)
    private_ip_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    private_ip_norm: Mapped[str | None] = mapped_column(String(64), nullable=True)
    nat_info: Mapped[str | None] = mapped_column(String(256), nullable=True)
    account_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)


class ParsedCafRecordModel(Base):
    """Normalized CAF record with full source provenance."""

    __tablename__ = "parsed_caf_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_caf_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_caf_file_same_case",
        ),
        Index("ix_caf_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    validation_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extra_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    subscriber_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    father_or_spouse_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    dob_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dob_norm: Mapped[date | None] = mapped_column(Date, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    id_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    id_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    mobile_number_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    mobile_number_norm: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sim_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iccid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    imei_at_activation: Mapped[str | None] = mapped_column(String(32), nullable=True)
    activation_date_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    activation_date_norm: Mapped[date | None] = mapped_column(Date, nullable=True)
    operator_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    circle_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_uncertain: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ParsedBankTransactionModel(Base):
    """Normalized bank transaction with decimal-safe amounts & source provenance."""

    __tablename__ = "parsed_bank_transactions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_bank_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_bank_file_same_case",
        ),
        Index("ix_bank_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    validation_outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    extra_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    txn_date_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    txn_date_norm: Mapped[date | None] = mapped_column(Date, nullable=True)
    txn_time_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    narration: Mapped[str | None] = mapped_column(Text, nullable=True)
    debit_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    credit_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    balance_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    txn_mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    counterparty_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    account_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    upi_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    utr_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dr_cr_ambiguous: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class RejectedRecordModel(Base):
    """Rejected or NEEDS_REVIEW source rows preserved with reasons and rules."""

    __tablename__ = "evidence_rejected_records"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_rej_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_rej_file_same_case",
        ),
        Index("ix_rej_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    source_relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    parser_name: Mapped[str] = mapped_column(String(64), nullable=False)
    parser_version: Mapped[str] = mapped_column(String(32), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_rule: Mapped[str] = mapped_column(String(128), nullable=False)
    reason: Mapped[str] = mapped_column(String(512), nullable=False)
    raw_preview_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")


class ProcessingWarningModel(Base):
    """Per-job and per-file processing warnings."""

    __tablename__ = "evidence_processing_warnings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_warn_job_same_case",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_warn_file_same_case",
        ),
        Index("ix_warn_case_job", "case_id", "job_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    job_id: Mapped[str] = mapped_column(String(36), nullable=False)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    source_row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    warning_code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
