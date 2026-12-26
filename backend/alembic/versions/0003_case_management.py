"""Case management, assignments, and immutable case history tables.

Revision ID: 0003_case_management
Revises: 0002_auth_session_audit
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_case_management"
down_revision: str | None = "0002_auth_session_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cases",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("crime_number", sa.String(length=64), nullable=False),
        sa.Column("incident_date", sa.Date(), nullable=False),
        sa.Column("police_station", sa.String(length=128), nullable=False),
        sa.Column("district", sa.String(length=128), nullable=False),
        sa.Column("normalized_crime_key", sa.String(length=320), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="OPEN"),
        sa.Column(
            "created_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_io_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "last_activity_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('OPEN', 'UNDER_INVESTIGATION', 'ON_HOLD', 'CLOSED')",
            name="ck_cases_status_valid",
        ),
        sa.CheckConstraint("version >= 1", name="ck_cases_version_positive"),
        sa.UniqueConstraint("normalized_crime_key", name="uq_cases_station_district_crime_no"),
        sa.UniqueConstraint(
            "created_by_id", "idempotency_key", name="uq_cases_creator_idempotency"
        ),
    )
    op.create_index("ix_cases_assigned_status", "cases", ["assigned_io_id", "status"])
    op.create_index(
        "ix_cases_assigned_activity", "cases", ["assigned_io_id", "last_activity_at"]
    )
    op.create_index(
        "ix_cases_assigned_district_station",
        "cases",
        ["assigned_io_id", "district", "police_station"],
    )
    op.create_index(
        "ix_cases_assigned_incident_date", "cases", ["assigned_io_id", "incident_date"]
    )

    op.create_table(
        "case_assignments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assignment_role",
            sa.String(length=24),
            nullable=False,
            server_default="LEAD_IO",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "assignment_role IN ('LEAD_IO', 'ASSIGNED_IO')",
            name="ck_case_assignments_role_valid",
        ),
        sa.UniqueConstraint("case_id", "user_id", name="uq_case_assignments_case_user"),
    )
    op.create_index("ix_case_assignments_case_id", "case_assignments", ["case_id"])
    op.create_index("ix_case_assignments_user_id", "case_assignments", ["user_id"])
    op.create_index(
        "ix_case_assignments_user_active",
        "case_assignments",
        ["user_id", "is_active", "case_id"],
    )

    op.create_table(
        "case_history_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "actor_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("summary", sa.String(length=512), nullable=False),
        sa.Column("changes_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("result", sa.String(length=16), nullable=False, server_default="SUCCESS"),
        sa.CheckConstraint(
            "result IN ('SUCCESS', 'DENIED', 'FAILURE')",
            name="ck_case_history_result_valid",
        ),
    )
    op.create_index("ix_case_history_case_id", "case_history_events", ["case_id"])
    op.create_index(
        "ix_case_history_case_occurred",
        "case_history_events",
        ["case_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_case_history_case_occurred", table_name="case_history_events")
    op.drop_index("ix_case_history_case_id", table_name="case_history_events")
    op.drop_table("case_history_events")

    op.drop_index("ix_case_assignments_user_active", table_name="case_assignments")
    op.drop_index("ix_case_assignments_user_id", table_name="case_assignments")
    op.drop_index("ix_case_assignments_case_id", table_name="case_assignments")
    op.drop_table("case_assignments")

    op.drop_index("ix_cases_assigned_incident_date", table_name="cases")
    op.drop_index("ix_cases_assigned_district_station", table_name="cases")
    op.drop_index("ix_cases_assigned_activity", table_name="cases")
    op.drop_index("ix_cases_assigned_status", table_name="cases")
    op.drop_table("cases")
