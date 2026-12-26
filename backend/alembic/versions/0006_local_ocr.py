"""Local offline OCR jobs, page results, configs, reviewed versions, and warnings.

Revision ID: 0006_local_ocr
Revises: 0005_evidence_parsing
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_local_ocr"
down_revision: str | None = "0005_evidence_parsing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ocr_engine_configs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("engine_name", sa.String(length=32), nullable=False, unique=True),
        sa.Column("engine_version", sa.String(length=64), nullable=True),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("license_name", sa.String(length=64), nullable=False),
        sa.Column("low_confidence_threshold", sa.Float(), nullable=False),
        sa.Column("default_dpi", sa.Integer(), nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ocr_language_configs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("language_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("is_available", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status_detail", sa.String(length=512), nullable=True),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "ocr_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "initiated_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("ocr_engine_name", sa.String(length=32), nullable=False),
        sa.Column("ocr_engine_version", sa.String(length=64), nullable=False),
        sa.Column("requested_languages", sa.String(length=32), nullable=False),
        sa.Column("low_confidence_threshold", sa.Float(), nullable=False),
        sa.Column("preprocessing_options_json", sa.Text(), nullable=False),
        sa.Column("requested_file_ids_json", sa.Text(), nullable=False),
        sa.Column("total_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("low_confidence_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_pages", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary_message", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_ocr_job_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_ocr_job_id_case"),
    )
    op.create_index("ix_ocr_job_case_created", "ocr_jobs", ["case_id", "created_at"])

    op.create_table(
        "ocr_page_results",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("source_filename", sa.String(length=255), nullable=False),
        sa.Column("source_relative_path", sa.Text(), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=False),
        sa.Column("ocr_engine_name", sa.String(length=32), nullable=False),
        sa.Column("ocr_engine_version", sa.String(length=64), nullable=False),
        sa.Column("language_config", sa.String(length=32), nullable=False),
        sa.Column("preprocessing_applied_json", sa.Text(), nullable=False),
        sa.Column("output_label", sa.String(length=64), nullable=False),
        sa.Column("extracted_text", sa.Text(), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column(
            "is_low_confidence",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("processing_status", sa.String(length=24), nullable=False),
        sa.Column("warning_detail", sa.String(length=512), nullable=True),
        sa.Column("error_detail", sa.String(length=512), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_status", sa.String(length=24), nullable=False),
        sa.Column(
            "reviewed_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.String(length=512), nullable=True),
        sa.CheckConstraint(
            "processing_status IN ('COMPLETED', 'FAILED', 'CANCELLED', 'UNSUPPORTED')",
            name="ck_ocr_page_status_valid",
        ),
        sa.CheckConstraint(
            "review_status IN ('UNREVIEWED', 'PENDING_REVIEW', 'ACCEPTED', 'REJECTED')",
            name="ck_ocr_page_review_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_ocr_page_id_case"),
        sa.UniqueConstraint(
            "job_id",
            "evidence_file_id",
            "page_number",
            name="uq_ocr_job_file_page",
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["ocr_jobs.id", "ocr_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_ocr_page_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ocr_page_file_same_case",
        ),
    )
    op.create_index("ix_ocr_page_case_job", "ocr_page_results", ["case_id", "job_id"])
    op.create_index("ix_ocr_page_case_file", "ocr_page_results", ["case_id", "evidence_file_id"])

    op.create_table(
        "ocr_reviewed_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("ocr_page_result_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("decision", sa.String(length=24), nullable=False),
        sa.Column("reviewed_text", sa.Text(), nullable=False),
        sa.Column("review_notes", sa.String(length=512), nullable=True),
        sa.Column("original_confidence_score", sa.Float(), nullable=True),
        sa.Column(
            "created_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "decision IN ('ACCEPTED', 'REJECTED', 'CORRECTED')",
            name="ck_ocr_rev_decision_valid",
        ),
        sa.UniqueConstraint(
            "ocr_page_result_id",
            "version_number",
            name="uq_ocr_rev_page_version",
        ),
        sa.ForeignKeyConstraint(
            ["ocr_page_result_id", "case_id"],
            ["ocr_page_results.id", "ocr_page_results.case_id"],
            ondelete="CASCADE",
            name="fk_ocr_rev_page_same_case",
        ),
    )
    op.create_index(
        "ix_ocr_rev_case_page", "ocr_reviewed_versions", ["case_id", "ocr_page_result_id"]
    )

    op.create_table(
        "ocr_processing_warnings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("warning_code", sa.String(length=64), nullable=False),
        sa.Column("message", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["ocr_jobs.id", "ocr_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_ocr_warn_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ocr_warn_file_same_case",
        ),
    )
    op.create_index("ix_ocr_warn_case_job", "ocr_processing_warnings", ["case_id", "job_id"])


def downgrade() -> None:
    op.drop_index("ix_ocr_warn_case_job", table_name="ocr_processing_warnings")
    op.drop_table("ocr_processing_warnings")
    op.drop_index("ix_ocr_rev_case_page", table_name="ocr_reviewed_versions")
    op.drop_table("ocr_reviewed_versions")
    op.drop_index("ix_ocr_page_case_file", table_name="ocr_page_results")
    op.drop_index("ix_ocr_page_case_job", table_name="ocr_page_results")
    op.drop_table("ocr_page_results")
    op.drop_index("ix_ocr_job_case_created", table_name="ocr_jobs")
    op.drop_table("ocr_jobs")
    op.drop_table("ocr_language_configs")
    op.drop_table("ocr_engine_configs")
