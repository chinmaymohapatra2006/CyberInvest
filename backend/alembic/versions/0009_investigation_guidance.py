"""Explainable investigation guidance, gaps, data-quality & immutable status history tables.

Revision ID: 0009_investigation_guidance
Revises: 0008_analysis_and_correlation
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_investigation_guidance"
down_revision: str | None = "0008_analysis_and_correlation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "guidance_rule_definitions",
        sa.Column("rule_id", sa.String(length=64), primary_key=True),
        sa.Column("rule_version", sa.String(length=32), primary_key=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("default_priority", sa.String(length=16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "guidance_evidence_gaps",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("gap_code", sa.String(length=64), nullable=False),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("detection_reason", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("source_references_json", sa.Text(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_guidance_gap_severity_valid",
        ),
        sa.UniqueConstraint("case_id", "gap_code", name="uq_guidance_gap_case_code"),
    )
    op.create_index("ix_guidance_gap_case_sev", "guidance_evidence_gaps", ["case_id", "severity"])

    op.create_table(
        "guidance_data_quality_issues",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("issue_key", sa.String(length=128), nullable=False),
        sa.Column("issue_type", sa.String(length=64), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("conflicting_sources_json", sa.Text(), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("is_reviewed", sa.Boolean(), nullable=False),
        sa.Column(
            "reviewed_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.String(length=512), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "severity IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_guidance_dq_severity_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_guidance_dq_id_case"),
        sa.UniqueConstraint("case_id", "issue_key", name="uq_guidance_dq_case_key"),
    )
    op.create_index(
        "ix_guidance_dq_case_reviewed",
        "guidance_data_quality_issues",
        ["case_id", "is_reviewed"],
    )

    op.create_table(
        "guidance_inconsistency_reviews",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("issue_id", sa.String(length=36), nullable=False),
        sa.Column(
            "actor_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["issue_id", "case_id"],
            ["guidance_data_quality_issues.id", "guidance_data_quality_issues.case_id"],
            ondelete="CASCADE",
            name="fk_guidance_dq_rev_same_case",
        ),
    )
    op.create_index(
        "ix_guidance_dq_rev_issue",
        "guidance_inconsistency_reviews",
        ["case_id", "issue_id", "created_at"],
    )

    op.create_table(
        "guidance_recommendations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("recommendation_key", sa.String(length=128), nullable=False),
        sa.Column("rule_id", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("triggering_observation", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("source_references_json", sa.Text(), nullable=False),
        sa.Column("suggested_steps_json", sa.Text(), nullable=False),
        sa.Column("priority", sa.String(length=16), nullable=False),
        sa.Column("priority_reason", sa.String(length=512), nullable=False),
        sa.Column("limitations", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "priority IN ('CRITICAL', 'HIGH', 'MEDIUM', 'LOW')",
            name="ck_guidance_rec_priority_valid",
        ),
        sa.CheckConstraint(
            "status IN ('NEW', 'REVIEWED', 'ACCEPTED', 'DISMISSED', 'COMPLETED')",
            name="ck_guidance_rec_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_guidance_rec_id_case"),
        sa.UniqueConstraint("case_id", "recommendation_key", name="uq_guidance_rec_case_key"),
    )
    op.create_index(
        "ix_guidance_rec_case_status_prio",
        "guidance_recommendations",
        ["case_id", "status", "priority"],
    )

    op.create_table(
        "guidance_recommendation_history",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("recommendation_id", sa.String(length=36), nullable=False),
        sa.Column(
            "actor_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_kind", sa.String(length=32), nullable=False),
        sa.Column("previous_status", sa.String(length=16), nullable=True),
        sa.Column("new_status", sa.String(length=16), nullable=True),
        sa.Column("previous_priority", sa.String(length=16), nullable=True),
        sa.Column("new_priority", sa.String(length=16), nullable=True),
        sa.Column("explanation", sa.String(length=512), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["recommendation_id", "case_id"],
            ["guidance_recommendations.id", "guidance_recommendations.case_id"],
            ondelete="CASCADE",
            name="fk_guidance_hist_rec_same_case",
        ),
    )
    op.create_index(
        "ix_guidance_hist_rec_time",
        "guidance_recommendation_history",
        ["case_id", "recommendation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_guidance_hist_rec_time", table_name="guidance_recommendation_history")
    op.drop_table("guidance_recommendation_history")
    op.drop_index("ix_guidance_rec_case_status_prio", table_name="guidance_recommendations")
    op.drop_table("guidance_recommendations")
    op.drop_index("ix_guidance_dq_rev_issue", table_name="guidance_inconsistency_reviews")
    op.drop_table("guidance_inconsistency_reviews")
    op.drop_index("ix_guidance_dq_case_reviewed", table_name="guidance_data_quality_issues")
    op.drop_table("guidance_data_quality_issues")
    op.drop_index("ix_guidance_gap_case_sev", table_name="guidance_evidence_gaps")
    op.drop_table("guidance_evidence_gaps")
    op.drop_table("guidance_rule_definitions")
