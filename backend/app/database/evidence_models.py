"""SQLAlchemy ORM models for Evidence Folder Assignment, Inventory, Integrity & Selection.

Enforces case-consistent relationships via composite foreign keys ((id, case_id))
so no evidence file, hash observation, or selection can reference another case's
folder assignment or file. Never stores original file contents.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class EvidenceFolderAssignmentModel(Base):
    """Explicit manual evidence folder assignment per case (at most 1 ACTIVE)."""

    __tablename__ = "evidence_folder_assignments"
    __table_args__ = (
        CheckConstraint(
            "assignment_status IN ('ACTIVE', 'SUPERSEDED')",
            name="ck_ev_folder_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_ev_folder_id_case"),
        Index(
            "uq_ev_active_folder_per_case",
            "case_id",
            unique=True,
            sqlite_where=text("assignment_status = 'ACTIVE'"),
            postgresql_where=text("assignment_status = 'ACTIVE'"),
        ),
        Index("ix_ev_folder_case_status", "case_id", "assignment_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    folder_path_resolved: Mapped[str] = mapped_column(Text, nullable=False)
    folder_name: Mapped[str] = mapped_column(String(255), nullable=False)
    assigned_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    assignment_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="ACTIVE"
    )
    previous_assignment_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("evidence_folder_assignments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reassignment_reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    superseded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    superseded_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )


class EvidenceScanTaskModel(Base):
    """Tracks bounded folder inventory and hashing scan tasks."""

    __tablename__ = "evidence_scan_tasks"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_ev_scan_status_valid",
        ),
        ForeignKeyConstraint(
            ["folder_assignment_id", "case_id"],
            ["evidence_folder_assignments.id", "evidence_folder_assignments.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_scan_folder_same_case",
        ),
        Index("ix_ev_scan_case_created", "case_id", "created_at"),
        Index("ix_ev_scan_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    folder_assignment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    initiated_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="QUEUED")
    total_discovered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    warning_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_bytes_hashed: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    summary_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class EvidenceFileModel(Base):
    """Inventoried evidence file metadata and preserved baseline hash."""

    __tablename__ = "evidence_files"
    __table_args__ = (
        CheckConstraint(
            "detected_category IN ('CSV', 'XLSX', 'XLS', 'PDF', 'IMAGE', 'TEXT', 'UNSUPPORTED')",
            name="ck_ev_file_category_valid",
        ),
        CheckConstraint(
            "signature_status IN ('MATCH', 'MISMATCH', 'UNKNOWN')",
            name="ck_ev_file_sig_status_valid",
        ),
        CheckConstraint(
            "integrity_status IN ('MATCH', 'CHANGED', 'MISSING', "
            "'UNREADABLE', 'VERIFICATION_ERROR', 'NOT_HASHED')",
            name="ck_ev_file_integrity_valid",
        ),
        CheckConstraint(
            "inventory_status IN ('INVENTORIED', 'WARNING', 'ERROR', 'MISSING')",
            name="ck_ev_file_inventory_valid",
        ),
        CheckConstraint(
            "classification IN ('CDR', 'IPDR', 'CAF', 'BANK', 'OTHER')",
            name="ck_ev_file_classification_valid",
        ),
        CheckConstraint(
            "classification_source IN ('SYSTEM_SUGGESTION', 'IO_CONFIRMED', 'IO_CORRECTED')",
            name="ck_ev_file_class_source_valid",
        ),
        ForeignKeyConstraint(
            ["folder_assignment_id", "case_id"],
            ["evidence_folder_assignments.id", "evidence_folder_assignments.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_file_folder_same_case",
        ),
        UniqueConstraint("id", "case_id", name="uq_ev_file_id_case"),
        UniqueConstraint(
            "case_id",
            "folder_assignment_id",
            "relative_path",
            name="uq_ev_file_case_folder_relpath",
        ),
        Index("ix_ev_file_case_category", "case_id", "detected_category"),
        Index("ix_ev_file_case_integrity", "case_id", "integrity_status"),
        Index("ix_ev_file_case_class", "case_id", "classification"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    folder_assignment_id: Mapped[str] = mapped_column(String(36), nullable=False)
    relative_path: Mapped[str] = mapped_column(Text, nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(32), nullable=False)
    detected_category: Mapped[str] = mapped_column(String(24), nullable=False)
    signature_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNKNOWN")
    pdf_text_capability: Mapped[str | None] = mapped_column(String(32), nullable=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    file_modified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    initial_scan_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_seen_scan_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    baseline_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latest_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    integrity_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="NOT_HASHED"
    )
    inventory_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="INVENTORIED"
    )
    warning_detail: Mapped[str | None] = mapped_column(String(512), nullable=True)

    classification: Mapped[str] = mapped_column(String(24), nullable=False, default="OTHER")
    classification_source: Mapped[str] = mapped_column(
        String(24), nullable=False, default="SYSTEM_SUGGESTION"
    )
    requires_change_acknowledgement: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    change_acknowledged_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    change_acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class EvidenceHashObservationModel(Base):
    """Append-only cryptographic hash observation ledger (preserves all baselines)."""

    __tablename__ = "evidence_hash_observations"
    __table_args__ = (
        CheckConstraint(
            "observation_kind IN ('INITIAL_BASELINE', 'RESCAN', 'REVERIFY')",
            name="ck_ev_obs_kind_valid",
        ),
        CheckConstraint(
            "verification_result IN ('MATCH', 'CHANGED', 'MISSING', "
            "'UNREADABLE', 'VERIFICATION_ERROR')",
            name="ck_ev_obs_result_valid",
        ),
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_obs_file_same_case",
        ),
        Index("ix_ev_obs_file_time", "evidence_file_id", "observed_at"),
        Index("ix_ev_obs_case_time", "case_id", "observed_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    scan_task_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evidence_scan_tasks.id", ondelete="SET NULL"), nullable=True
    )
    algorithm: Mapped[str] = mapped_column(String(16), nullable=False, default="SHA-256")
    hash_value: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    observed_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    observation_kind: Mapped[str] = mapped_column(String(24), nullable=False)
    verification_result: Mapped[str] = mapped_column(String(24), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)


class EvidenceSelectionModel(Base):
    """Case-scoped file selection state for future deterministic processing."""

    __tablename__ = "evidence_selections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_sel_file_same_case",
        ),
        UniqueConstraint("case_id", "evidence_file_id", name="uq_ev_selection_case_file"),
        Index("ix_ev_sel_case_selected", "case_id", "is_selected"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    evidence_file_id: Mapped[str] = mapped_column(String(36), nullable=False)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    selected_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    selected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    is_selected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
