"""Document templates, generated reports/letters/emails & immutable version history.

Revision ID: 0011_document_generation
Revises: 0010_legal_reference_system
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_document_generation"
down_revision: str | None = "0010_legal_reference_system"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "document_templates",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("template_code", sa.String(length=64), nullable=False),
        sa.Column("document_type", sa.String(length=24), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("required_fields_json", sa.Text(), nullable=False),
        sa.Column("template_schema_json", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "document_type IN ('REPORT', 'OFFICIAL_LETTER', 'EMAIL_DRAFT')",
            name="ck_doc_tpl_type_valid",
        ),
        sa.CheckConstraint("language IN ('en', 'ta')", name="ck_doc_tpl_lang_valid"),
        sa.UniqueConstraint("template_code", "version", name="uq_doc_tpl_code_ver"),
    )

    op.create_table(
        "document_template_history",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "template_id",
            sa.String(length=36),
            sa.ForeignKey("document_templates.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("template_code", sa.String(length=64), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("change_note", sa.String(length=512), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "generated_documents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("document_type", sa.String(length=24), nullable=False),
        sa.Column("format", sa.String(length=16), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "parent_document_id",
            sa.String(length=36),
            sa.ForeignKey("generated_documents.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("is_superseded", sa.Boolean(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column(
            "template_id",
            sa.String(length=36),
            sa.ForeignKey("document_templates.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("template_code", sa.String(length=64), nullable=False),
        sa.Column("template_version", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("output_filename", sa.String(length=255), nullable=False),
        sa.Column("storage_relpath", sa.String(length=512), nullable=True),
        sa.Column("file_sha256", sa.String(length=64), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("source_fingerprint_sha256", sa.String(length=64), nullable=False),
        sa.Column("selected_sources_json", sa.Text(), nullable=False),
        sa.Column("rendered_preview_json", sa.Text(), nullable=False),
        sa.Column("sensitive_identifiers_confirmed", sa.Boolean(), nullable=False),
        sa.Column(
            "created_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "finalized_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_detail", sa.String(length=512), nullable=True),
        sa.CheckConstraint(
            "document_type IN ('REPORT', 'OFFICIAL_LETTER', 'EMAIL_DRAFT')",
            name="ck_gen_doc_type_valid",
        ),
        sa.CheckConstraint("format IN ('PDF', 'DOCX', 'TXT')", name="ck_gen_doc_fmt_valid"),
        sa.CheckConstraint("language IN ('en', 'ta')", name="ck_gen_doc_lang_valid"),
        sa.CheckConstraint(
            "status IN ('PREVIEW', 'FINALIZED', 'FAILED', 'INVALIDATED')",
            name="ck_gen_doc_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_gen_doc_id_case"),
    )
    op.create_index("ix_gen_doc_case_created", "generated_documents", ["case_id", "created_at"])

    op.create_table(
        "generated_document_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("document_id", sa.String(length=36), nullable=False),
        sa.Column(
            "actor_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("detail", sa.String(length=512), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["document_id", "case_id"],
            ["generated_documents.id", "generated_documents.case_id"],
            ondelete="CASCADE",
            name="fk_gen_doc_evt_same_case",
        ),
    )
    op.create_index(
        "ix_gen_doc_evt_doc",
        "generated_document_events",
        ["case_id", "document_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_gen_doc_evt_doc", table_name="generated_document_events")
    op.drop_table("generated_document_events")
    op.drop_index("ix_gen_doc_case_created", table_name="generated_documents")
    op.drop_table("generated_documents")
    op.drop_table("document_template_history")
    op.drop_table("document_templates")
