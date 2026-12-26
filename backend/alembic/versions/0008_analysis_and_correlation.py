"""Deterministic investigation analysis tables and query performance indexes.

Revision ID: 0008_analysis_and_correlation
Revises: 0007_chat_and_agent
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_analysis_and_correlation"
down_revision: str | None = "0007_chat_and_agent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analysis_jobs",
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
        sa.Column("analysis_type", sa.String(length=64), nullable=False),
        sa.Column("algorithm_version", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("parameters_json", sa.Text(), nullable=False),
        sa.Column("parameters_hash", sa.String(length=64), nullable=False),
        sa.Column("progress_pct", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_input_records", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("warnings_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("summary_message", sa.String(length=512), nullable=True),
        sa.Column("error_detail", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'FAILED', 'CANCELLED')",
            name="ck_analysis_job_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_analysis_job_id_case"),
    )
    op.create_index("ix_analysis_job_case_created", "analysis_jobs", ["case_id", "created_at"])

    op.create_table(
        "analysis_results",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("analysis_type", sa.String(length=64), nullable=False),
        sa.Column("result_key", sa.String(length=128), nullable=False),
        sa.Column("algorithm_version", sa.String(length=32), nullable=False),
        sa.Column("finding_category", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("method_description", sa.Text(), nullable=False),
        sa.Column("parameters_json", sa.Text(), nullable=False),
        sa.Column("result_payload_json", sa.Text(), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("data_quality_note", sa.String(length=512), nullable=True),
        sa.Column("source_references_json", sa.Text(), nullable=False),
        sa.Column("input_record_ids_json", sa.Text(), nullable=False),
        sa.Column(
            "executed_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "finding_category IN ('OBSERVED_FACT', 'CALCULATED_STATISTIC', "
            "'POTENTIAL_INDICATOR', 'DATA_INCONSISTENCY', 'INSUFFICIENT_DATA')",
            name="ck_analysis_finding_cat_valid",
        ),
        sa.UniqueConstraint(
            "job_id",
            "analysis_type",
            "result_key",
            name="uq_analysis_job_type_key",
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["analysis_jobs.id", "analysis_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_analysis_res_job_same_case",
        ),
    )
    op.create_index("ix_analysis_res_case_job", "analysis_results", ["case_id", "job_id"])

    # Additional analytical query indexes for 100k+ row latency targets
    op.create_index(
        "ix_cdr_case_called", "parsed_cdr_records", ["case_id", "called_number_norm"]
    )
    op.create_index(
        "ix_cdr_case_ts", "parsed_cdr_records", ["case_id", "call_timestamp_utc"]
    )
    op.create_index("ix_cdr_case_imei", "parsed_cdr_records", ["case_id", "imei"])
    op.create_index("ix_cdr_case_imsi", "parsed_cdr_records", ["case_id", "imsi"])
    op.create_index(
        "ix_ipdr_case_srcip", "parsed_ipdr_records", ["case_id", "source_ip_norm"]
    )
    op.create_index(
        "ix_bank_case_date", "parsed_bank_transactions", ["case_id", "txn_date_norm"]
    )
    op.create_index(
        "ix_caf_case_mobile", "parsed_caf_records", ["case_id", "mobile_number_norm"]
    )


def downgrade() -> None:
    op.drop_index("ix_caf_case_mobile", table_name="parsed_caf_records")
    op.drop_index("ix_bank_case_date", table_name="parsed_bank_transactions")
    op.drop_index("ix_ipdr_case_srcip", table_name="parsed_ipdr_records")
    op.drop_index("ix_cdr_case_imsi", table_name="parsed_cdr_records")
    op.drop_index("ix_cdr_case_imei", table_name="parsed_cdr_records")
    op.drop_index("ix_cdr_case_ts", table_name="parsed_cdr_records")
    op.drop_index("ix_cdr_case_called", table_name="parsed_cdr_records")
    op.drop_index("ix_analysis_res_case_job", table_name="analysis_results")
    op.drop_table("analysis_results")
    op.drop_index("ix_analysis_job_case_created", table_name="analysis_jobs")
    op.drop_table("analysis_jobs")
