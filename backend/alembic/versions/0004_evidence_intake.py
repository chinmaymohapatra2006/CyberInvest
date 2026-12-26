"""Evidence folder assignment, scan tasks, files, hash observations, and selections.

Revision ID: 0004_evidence_intake
Revises: 0003_case_management
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_evidence_intake"
down_revision: str | None = "0003_case_management"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "evidence_folder_assignments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("folder_path_resolved", sa.Text(), nullable=False),
        sa.Column("folder_name", sa.String(length=255), nullable=False),
        sa.Column(
            "assigned_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "assignment_status",
            sa.String(length=24),
            nullable=False,
            server_default="ACTIVE",
        ),
        sa.Column(
            "previous_assignment_id",
            sa.String(length=36),
            sa.ForeignKey("evidence_folder_assignments.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reassignment_reason", sa.String(length=512), nullable=True),
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "superseded_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "assignment_status IN ('ACTIVE', 'SUPERSEDED')",
            name="ck_ev_folder_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_ev_folder_id_case"),
    )
    op.create_index(
        "ix_ev_folder_case_status",
        "evidence_folder_assignments",
        ["case_id", "assignment_status"],
    )
    op.create_index(
        "uq_ev_active_folder_per_case",
        "evidence_folder_assignments",
        ["case_id"],
        unique=True,
        sqlite_where=sa.text("assignment_status = 'ACTIVE'"),
        postgresql_where=sa.text("assignment_status = 'ACTIVE'"),
    )

    op.create_table(
        "evidence_scan_tasks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("folder_assignment_id", sa.String(length=36), nullable=False),
        sa.Column(
            "initiated_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="QUEUED"),
        sa.Column("total_discovered", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("warning_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_bytes_hashed", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("summary_message", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_ev_scan_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["folder_assignment_id", "case_id"],
            ["evidence_folder_assignments.id", "evidence_folder_assignments.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_scan_folder_same_case",
        ),
    )
    op.create_index("ix_ev_scan_case_created", "evidence_scan_tasks", ["case_id", "created_at"])
    op.create_index("ix_ev_scan_status", "evidence_scan_tasks", ["status"])

    op.create_table(
        "evidence_files",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("folder_assignment_id", sa.String(length=36), nullable=False),
        sa.Column("relative_path", sa.Text(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("file_extension", sa.String(length=32), nullable=False),
        sa.Column("detected_category", sa.String(length=24), nullable=False),
        sa.Column(
            "signature_status", sa.String(length=32), nullable=False, server_default="UNKNOWN"
        ),
        sa.Column("pdf_text_capability", sa.String(length=32), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("file_modified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "initial_scan_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_seen_scan_id", sa.String(length=36), nullable=True),
        sa.Column("baseline_sha256", sa.String(length=64), nullable=True),
        sa.Column("latest_sha256", sa.String(length=64), nullable=True),
        sa.Column(
            "integrity_status",
            sa.String(length=24),
            nullable=False,
            server_default="NOT_HASHED",
        ),
        sa.Column(
            "inventory_status",
            sa.String(length=32),
            nullable=False,
            server_default="INVENTORIED",
        ),
        sa.Column("warning_detail", sa.String(length=512), nullable=True),
        sa.Column("classification", sa.String(length=24), nullable=False, server_default="OTHER"),
        sa.Column(
            "classification_source",
            sa.String(length=24),
            nullable=False,
            server_default="SYSTEM_SUGGESTION",
        ),
        sa.Column(
            "requires_change_acknowledgement",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "change_acknowledged_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("change_acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "detected_category IN ('CSV', 'XLSX', 'XLS', 'PDF', 'IMAGE', 'TEXT', 'UNSUPPORTED')",
            name="ck_ev_file_category_valid",
        ),
        sa.CheckConstraint(
            "signature_status IN ('MATCH', 'MISMATCH', 'UNKNOWN')",
            name="ck_ev_file_sig_status_valid",
        ),
        sa.CheckConstraint(
            "integrity_status IN ('MATCH', 'CHANGED', 'MISSING', "
            "'UNREADABLE', 'VERIFICATION_ERROR', 'NOT_HASHED')",
            name="ck_ev_file_integrity_valid",
        ),
        sa.CheckConstraint(
            "inventory_status IN ('INVENTORIED', 'WARNING', 'ERROR', 'MISSING')",
            name="ck_ev_file_inventory_valid",
        ),
        sa.CheckConstraint(
            "classification IN ('CDR', 'IPDR', 'CAF', 'BANK', 'OTHER')",
            name="ck_ev_file_classification_valid",
        ),
        sa.CheckConstraint(
            "classification_source IN ('SYSTEM_SUGGESTION', 'IO_CONFIRMED', 'IO_CORRECTED')",
            name="ck_ev_file_class_source_valid",
        ),
        sa.ForeignKeyConstraint(
            ["folder_assignment_id", "case_id"],
            ["evidence_folder_assignments.id", "evidence_folder_assignments.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_file_folder_same_case",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_ev_file_id_case"),
        sa.UniqueConstraint(
            "case_id",
            "folder_assignment_id",
            "relative_path",
            name="uq_ev_file_case_folder_relpath",
        ),
    )
    op.create_index("ix_ev_file_case_category", "evidence_files", ["case_id", "detected_category"])
    op.create_index("ix_ev_file_case_integrity", "evidence_files", ["case_id", "integrity_status"])
    op.create_index("ix_ev_file_case_class", "evidence_files", ["case_id", "classification"])

    op.create_table(
        "evidence_hash_observations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column(
            "scan_task_id",
            sa.String(length=36),
            sa.ForeignKey("evidence_scan_tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("algorithm", sa.String(length=16), nullable=False, server_default="SHA-256"),
        sa.Column("hash_value", sa.String(length=64), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "observed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "observed_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("observation_kind", sa.String(length=24), nullable=False),
        sa.Column("verification_result", sa.String(length=24), nullable=False),
        sa.Column("detail", sa.String(length=512), nullable=True),
        sa.CheckConstraint(
            "observation_kind IN ('INITIAL_BASELINE', 'RESCAN', 'REVERIFY')",
            name="ck_ev_obs_kind_valid",
        ),
        sa.CheckConstraint(
            "verification_result IN ('MATCH', 'CHANGED', 'MISSING', "
            "'UNREADABLE', 'VERIFICATION_ERROR')",
            name="ck_ev_obs_result_valid",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_obs_file_same_case",
        ),
    )
    op.create_index(
        "ix_ev_obs_file_time",
        "evidence_hash_observations",
        ["evidence_file_id", "observed_at"],
    )
    op.create_index("ix_ev_obs_case_time", "evidence_hash_observations", ["case_id", "observed_at"])

    op.create_table(
        "evidence_selections",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column(
            "selected_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "selected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("is_selected", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ev_sel_file_same_case",
        ),
        sa.UniqueConstraint("case_id", "evidence_file_id", name="uq_ev_selection_case_file"),
    )
    op.create_index("ix_ev_sel_case_selected", "evidence_selections", ["case_id", "is_selected"])


def downgrade() -> None:
    op.drop_index("ix_ev_sel_case_selected", table_name="evidence_selections")
    op.drop_table("evidence_selections")
    op.drop_index("ix_ev_obs_case_time", table_name="evidence_hash_observations")
    op.drop_index("ix_ev_obs_file_time", table_name="evidence_hash_observations")
    op.drop_table("evidence_hash_observations")
    op.drop_index("ix_ev_file_case_class", table_name="evidence_files")
    op.drop_index("ix_ev_file_case_integrity", table_name="evidence_files")
    op.drop_index("ix_ev_file_case_category", table_name="evidence_files")
    op.drop_table("evidence_files")
    op.drop_index("ix_ev_scan_status", table_name="evidence_scan_tasks")
    op.drop_index("ix_ev_scan_case_created", table_name="evidence_scan_tasks")
    op.drop_table("evidence_scan_tasks")
    op.drop_index("uq_ev_active_folder_per_case", table_name="evidence_folder_assignments")
    op.drop_index("ix_ev_folder_case_status", table_name="evidence_folder_assignments")
    op.drop_table("evidence_folder_assignments")
