"""Evidence parsing jobs, mappings, extracted records, rejections, and warnings.

Revision ID: 0005_evidence_parsing
Revises: 0004_evidence_intake
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_evidence_parsing"
down_revision: str | None = "0004_evidence_intake"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "evidence_processing_jobs",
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
        sa.Column("status", sa.String(length=32), nullable=False, server_default="QUEUED"),
        sa.Column("total_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_files", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_rows_read", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("accepted_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "accepted_with_warnings_rows", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("rejected_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("needs_review_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "cancel_requested", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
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
            name="ck_proc_job_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_proc_job_id_case"),
    )
    op.create_index(
        "ix_proc_job_case_created", "evidence_processing_jobs", ["case_id", "created_at"]
    )

    op.create_table(
        "evidence_column_mappings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False),
        sa.Column("mapping_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("header_row_index", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("detected_headers_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("mappings_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("confidence_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("ambiguous_fields_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("is_confirmed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "confirmed_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_col_map_file_same_case",
        ),
    )
    op.create_index(
        "ix_col_map_case_file_ver",
        "evidence_column_mappings",
        ["case_id", "evidence_file_id", "mapping_version"],
    )

    op.create_table(
        "evidence_processing_file_summaries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("parser_name", sa.String(length=64), nullable=False),
        sa.Column("parser_version", sa.String(length=32), nullable=False),
        sa.Column("mapping_id", sa.String(length=36), nullable=True),
        sa.Column("mapping_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="QUEUED"),
        sa.Column("integrity_verified_sha256", sa.String(length=64), nullable=True),
        sa.Column("rows_read", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("accepted_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("warning_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rejected_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("needs_review_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("message", sa.String(length=512), nullable=True),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', "
            "'COMPLETED_WITH_WARNINGS', 'REQUIRES_OCR', 'FAILED', 'CANCELLED')",
            name="ck_proc_file_status_valid",
        ),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_proc_file_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_proc_file_ev_same_case",
        ),
        sa.UniqueConstraint("job_id", "evidence_file_id", name="uq_proc_file_job_ev"),
    )

    def _prov_cols() -> list[sa.Column[object]]:
        return [
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("case_id", sa.String(length=36), nullable=False),
            sa.Column("job_id", sa.String(length=36), nullable=False),
            sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
            sa.Column("source_filename", sa.String(length=255), nullable=False),
            sa.Column("source_relative_path", sa.Text(), nullable=False),
            sa.Column("source_row_number", sa.Integer(), nullable=True),
            sa.Column("source_page_number", sa.Integer(), nullable=True),
            sa.Column("parser_name", sa.String(length=64), nullable=False),
            sa.Column("parser_version", sa.String(length=32), nullable=False),
            sa.Column("source_sha256", sa.String(length=64), nullable=False),
            sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("validation_outcome", sa.String(length=32), nullable=False),
            sa.Column("validation_notes", sa.String(length=512), nullable=True),
            sa.Column("extra_fields_json", sa.Text(), nullable=False, server_default="{}"),
        ]

    op.create_table(
        "parsed_cdr_records",
        *_prov_cols(),
        sa.Column("calling_number_raw", sa.String(length=64), nullable=True),
        sa.Column("calling_number_norm", sa.String(length=32), nullable=True),
        sa.Column("called_number_raw", sa.String(length=64), nullable=True),
        sa.Column("called_number_norm", sa.String(length=32), nullable=True),
        sa.Column("call_date_raw", sa.String(length=64), nullable=True),
        sa.Column("call_time_raw", sa.String(length=64), nullable=True),
        sa.Column("call_timestamp_raw", sa.String(length=128), nullable=True),
        sa.Column("call_timestamp_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("call_type", sa.String(length=64), nullable=True),
        sa.Column("imei", sa.String(length=32), nullable=True),
        sa.Column("imsi", sa.String(length=32), nullable=True),
        sa.Column("cell_id", sa.String(length=64), nullable=True),
        sa.Column("tower_location", sa.String(length=256), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_cdr_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_cdr_file_same_case",
        ),
    )
    op.create_index("ix_cdr_case_job", "parsed_cdr_records", ["case_id", "job_id"])
    op.create_index(
        "ix_cdr_case_calling", "parsed_cdr_records", ["case_id", "calling_number_norm"]
    )

    op.create_table(
        "parsed_ipdr_records",
        *_prov_cols(),
        sa.Column("source_ip_raw", sa.String(length=64), nullable=True),
        sa.Column("source_ip_norm", sa.String(length=64), nullable=True),
        sa.Column("source_ip_scope", sa.String(length=16), nullable=True),
        sa.Column("destination_ip_raw", sa.String(length=64), nullable=True),
        sa.Column("destination_ip_norm", sa.String(length=64), nullable=True),
        sa.Column("destination_ip_scope", sa.String(length=16), nullable=True),
        sa.Column("source_port", sa.Integer(), nullable=True),
        sa.Column("destination_port", sa.Integer(), nullable=True),
        sa.Column("protocol", sa.String(length=32), nullable=True),
        sa.Column("session_start_raw", sa.String(length=128), nullable=True),
        sa.Column("session_start_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("session_end_raw", sa.String(length=128), nullable=True),
        sa.Column("session_end_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column("session_duration_seconds", sa.Integer(), nullable=True),
        sa.Column("data_volume_bytes", sa.BigInteger(), nullable=True),
        sa.Column("public_ip_raw", sa.String(length=64), nullable=True),
        sa.Column("public_ip_norm", sa.String(length=64), nullable=True),
        sa.Column("private_ip_raw", sa.String(length=64), nullable=True),
        sa.Column("private_ip_norm", sa.String(length=64), nullable=True),
        sa.Column("nat_info", sa.String(length=256), nullable=True),
        sa.Column("account_reference", sa.String(length=128), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_ipdr_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_ipdr_file_same_case",
        ),
    )
    op.create_index("ix_ipdr_case_job", "parsed_ipdr_records", ["case_id", "job_id"])

    op.create_table(
        "parsed_caf_records",
        *_prov_cols(),
        sa.Column("subscriber_name", sa.String(length=256), nullable=True),
        sa.Column("father_or_spouse_name", sa.String(length=256), nullable=True),
        sa.Column("dob_raw", sa.String(length=64), nullable=True),
        sa.Column("dob_norm", sa.Date(), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("id_type", sa.String(length=64), nullable=True),
        sa.Column("id_number", sa.String(length=128), nullable=True),
        sa.Column("mobile_number_raw", sa.String(length=64), nullable=True),
        sa.Column("mobile_number_norm", sa.String(length=32), nullable=True),
        sa.Column("sim_number", sa.String(length=64), nullable=True),
        sa.Column("iccid", sa.String(length=64), nullable=True),
        sa.Column("imei_at_activation", sa.String(length=32), nullable=True),
        sa.Column("activation_date_raw", sa.String(length=64), nullable=True),
        sa.Column("activation_date_norm", sa.Date(), nullable=True),
        sa.Column("operator_name", sa.String(length=128), nullable=True),
        sa.Column("circle_name", sa.String(length=128), nullable=True),
        sa.Column("is_uncertain", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_caf_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_caf_file_same_case",
        ),
    )
    op.create_index("ix_caf_case_job", "parsed_caf_records", ["case_id", "job_id"])

    op.create_table(
        "parsed_bank_transactions",
        *_prov_cols(),
        sa.Column("txn_date_raw", sa.String(length=64), nullable=True),
        sa.Column("txn_date_norm", sa.Date(), nullable=True),
        sa.Column("txn_time_raw", sa.String(length=64), nullable=True),
        sa.Column("narration", sa.Text(), nullable=True),
        sa.Column("debit_amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("credit_amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("balance_amount", sa.Numeric(18, 2), nullable=True),
        sa.Column("currency", sa.String(length=16), nullable=True),
        sa.Column("txn_mode", sa.String(length=64), nullable=True),
        sa.Column("counterparty_name", sa.String(length=256), nullable=True),
        sa.Column("account_reference", sa.String(length=128), nullable=True),
        sa.Column("upi_id", sa.String(length=128), nullable=True),
        sa.Column("utr_reference", sa.String(length=128), nullable=True),
        sa.Column("dr_cr_ambiguous", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_bank_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_bank_file_same_case",
        ),
    )
    op.create_index("ix_bank_case_job", "parsed_bank_transactions", ["case_id", "job_id"])

    op.create_table(
        "evidence_rejected_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("source_filename", sa.String(length=255), nullable=False),
        sa.Column("source_relative_path", sa.Text(), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=True),
        sa.Column("source_page_number", sa.Integer(), nullable=True),
        sa.Column("parser_name", sa.String(length=64), nullable=False),
        sa.Column("parser_version", sa.String(length=32), nullable=False),
        sa.Column("source_sha256", sa.String(length=64), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("validation_rule", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=512), nullable=False),
        sa.Column("raw_preview_json", sa.Text(), nullable=False, default="{}"),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_rej_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_rej_file_same_case",
        ),
    )
    op.create_index("ix_rej_case_job", "evidence_rejected_records", ["case_id", "job_id"])

    op.create_table(
        "evidence_processing_warnings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("job_id", sa.String(length=36), nullable=False),
        sa.Column("evidence_file_id", sa.String(length=36), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=True),
        sa.Column("source_page_number", sa.Integer(), nullable=True),
        sa.Column("warning_code", sa.String(length=64), nullable=False),
        sa.Column("message", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id", "case_id"],
            ["evidence_processing_jobs.id", "evidence_processing_jobs.case_id"],
            ondelete="CASCADE",
            name="fk_warn_job_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_file_id", "case_id"],
            ["evidence_files.id", "evidence_files.case_id"],
            ondelete="RESTRICT",
            name="fk_warn_file_same_case",
        ),
    )
    op.create_index("ix_warn_case_job", "evidence_processing_warnings", ["case_id", "job_id"])


def downgrade() -> None:
    op.drop_index("ix_warn_case_job", table_name="evidence_processing_warnings")
    op.drop_table("evidence_processing_warnings")
    op.drop_index("ix_rej_case_job", table_name="evidence_rejected_records")
    op.drop_table("evidence_rejected_records")
    op.drop_index("ix_bank_case_job", table_name="parsed_bank_transactions")
    op.drop_table("parsed_bank_transactions")
    op.drop_index("ix_caf_case_job", table_name="parsed_caf_records")
    op.drop_table("parsed_caf_records")
    op.drop_index("ix_ipdr_case_job", table_name="parsed_ipdr_records")
    op.drop_table("parsed_ipdr_records")
    op.drop_index("ix_cdr_case_calling", table_name="parsed_cdr_records")
    op.drop_index("ix_cdr_case_job", table_name="parsed_cdr_records")
    op.drop_table("parsed_cdr_records")
    op.drop_table("evidence_processing_file_summaries")
    op.drop_index("ix_col_map_case_file_ver", table_name="evidence_column_mappings")
    op.drop_table("evidence_column_mappings")
    op.drop_index("ix_proc_job_case_created", table_name="evidence_processing_jobs")
    op.drop_table("evidence_processing_jobs")
