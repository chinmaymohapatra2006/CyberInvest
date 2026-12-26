"""Versioned Indian legal references, offline packages, amendments & case-linked advisory.

Revision ID: 0010_legal_reference_system
Revises: 0009_investigation_guidance
Create Date: 2026-12-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_legal_reference_system"
down_revision: str | None = "0009_investigation_guidance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "legal_source_authorities",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("code", sa.String(length=64), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("official_base_url", sa.String(length=512), nullable=False),
        sa.Column("jurisdiction", sa.String(length=64), nullable=False),
        sa.Column("is_official", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "legal_packages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("package_version", sa.String(length=64), nullable=False, unique=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("created_at_package", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("installed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "installed_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("signature_status", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("provisions_count", sa.Integer(), nullable=False),
        sa.Column("metadata_json", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'SUPERSEDED', 'OUTDATED')",
            name="ck_legal_pkg_status_valid",
        ),
    )

    op.create_table(
        "legal_acts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("act_code", sa.String(length=64), nullable=False, unique=True),
        sa.Column("act_name", sa.String(length=256), nullable=False),
        sa.Column("short_name", sa.String(length=64), nullable=False),
        sa.Column("act_number", sa.String(length=64), nullable=True),
        sa.Column("enactment_year", sa.Integer(), nullable=False),
        sa.Column("commencement_date", sa.Date(), nullable=True),
        sa.Column("repealed_date", sa.Date(), nullable=True),
        sa.Column("repeals_act_code", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column(
            "source_authority_id",
            sa.String(length=36),
            sa.ForeignKey("legal_source_authorities.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("official_url", sa.String(length=512), nullable=False),
        sa.CheckConstraint(
            "status IN ('IN_FORCE', 'REPEALED', 'PARTIALLY_COMMENCED')",
            name="ck_legal_act_status_valid",
        ),
    )

    op.create_table(
        "legal_provisions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "act_id",
            sa.String(length=36),
            sa.ForeignKey("legal_acts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("section_number", sa.String(length=64), nullable=False),
        sa.Column("heading", sa.String(length=256), nullable=False),
        sa.Column("topic_tags_json", sa.Text(), nullable=False),
        sa.Column("keywords", sa.Text(), nullable=False),
        sa.Column("current_version_id", sa.String(length=36), nullable=True),
        sa.Column("repealed_or_superseded", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("act_id", "section_number", name="uq_legal_prov_act_sec"),
    )
    op.create_index("ix_legal_prov_act_sec", "legal_provisions", ["act_id", "section_number"])

    op.create_table(
        "legal_provision_versions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "provision_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provisions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version_identifier", sa.String(length=64), nullable=False),
        sa.Column(
            "package_id",
            sa.String(length=36),
            sa.ForeignKey("legal_packages.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("statutory_text", sa.Text(), nullable=True),
        sa.Column("is_verbatim_text", sa.Boolean(), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("amendment_note", sa.String(length=512), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("official_source_url", sa.String(length=512), nullable=False),
        sa.Column(
            "source_authority_id",
            sa.String(length=36),
            sa.ForeignKey("legal_source_authorities.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("provision_sha256", sa.String(length=64), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "verification_status IN ('VERIFIED_OFFICIAL_TEXT', "
            "'VERIFIED_OFFICIAL_SUMMARY', 'UNVERIFIED', 'OUTDATED')",
            name="ck_legal_ver_status_valid",
        ),
        sa.UniqueConstraint("provision_id", "version_identifier", name="uq_legal_prov_ver_id"),
    )
    op.create_index(
        "ix_legal_pver_prov_current",
        "legal_provision_versions",
        ["provision_id", "is_current"],
    )

    op.create_table(
        "legal_amendments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "provision_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provisions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "from_version_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "to_version_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("amending_act_or_gazette", sa.String(length=256), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "legal_verifications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "provision_version_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("verified_by", sa.String(length=128), nullable=False),
        sa.Column("authority_url", sa.String(length=512), nullable=False),
        sa.Column("verification_status", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.String(length=512), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "legal_search_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("query_text", sa.String(length=256), nullable=False),
        sa.Column("act_filter", sa.String(length=64), nullable=True),
        sa.Column("results_count", sa.Integer(), nullable=False),
        sa.Column("searched_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "case_legal_references",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "provision_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provisions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "provision_version_id",
            sa.String(length=36),
            sa.ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("question_asked", sa.String(length=512), nullable=False),
        sa.Column("advisory_payload_json", sa.Text(), nullable=False),
        sa.Column("requires_legal_cell_review", sa.Boolean(), nullable=False),
        sa.Column("marked_for_review", sa.Boolean(), nullable=False),
        sa.Column("review_notes", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_case_legal_case_created",
        "case_legal_references",
        ["case_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_case_legal_case_created", table_name="case_legal_references")
    op.drop_table("case_legal_references")
    op.drop_table("legal_search_logs")
    op.drop_table("legal_verifications")
    op.drop_table("legal_amendments")
    op.drop_index("ix_legal_pver_prov_current", table_name="legal_provision_versions")
    op.drop_table("legal_provision_versions")
    op.drop_index("ix_legal_prov_act_sec", table_name="legal_provisions")
    op.drop_table("legal_provisions")
    op.drop_table("legal_acts")
    op.drop_table("legal_packages")
    op.drop_table("legal_source_authorities")
