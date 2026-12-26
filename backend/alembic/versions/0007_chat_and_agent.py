"""Case-scoped investigation conversations, messages, and deterministic agent executions.

Revision ID: 0007_chat_and_agent
Revises: 0006_local_ocr
Create Date: 2026-12-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_chat_and_agent"
down_revision: str | None = "0006_local_ocr"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "investigation_conversations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "case_id",
            sa.String(length=36),
            sa.ForeignKey("cases.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "created_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("id", "case_id", name="uq_conv_id_case"),
    )
    op.create_index(
        "ix_conv_case_updated",
        "investigation_conversations",
        ["case_id", "updated_at"],
    )

    op.create_table(
        "agent_executions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column(
            "initiated_by_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("request_category", sa.String(length=64), nullable=False),
        sa.Column("workflow_name", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("selected_tool_id", sa.String(length=64), nullable=True),
        sa.Column("tool_version", sa.String(length=32), nullable=True),
        sa.Column("validated_params_json", sa.Text(), nullable=False),
        sa.Column("response_type", sa.String(length=48), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.String(length=512), nullable=True),
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_agent_exec_status_valid",
        ),
        sa.UniqueConstraint("id", "case_id", name="uq_agent_exec_id_case"),
        sa.ForeignKeyConstraint(
            ["conversation_id", "case_id"],
            ["investigation_conversations.id", "investigation_conversations.case_id"],
            ondelete="CASCADE",
            name="fk_exec_conv_same_case",
        ),
    )
    op.create_index("ix_exec_case_created", "agent_executions", ["case_id", "created_at"])

    op.create_table(
        "investigation_messages",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("conversation_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=24), nullable=False),
        sa.Column("original_text", sa.Text(), nullable=False),
        sa.Column("detected_language", sa.String(length=16), nullable=False),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("agent_execution_id", sa.String(length=36), nullable=True),
        sa.Column("response_type", sa.String(length=48), nullable=False),
        sa.Column("structured_payload_json", sa.Text(), nullable=True),
        sa.Column("evidence_citations_json", sa.Text(), nullable=False),
        sa.Column("warnings_json", sa.Text(), nullable=False),
        sa.Column("uncertainty_notes", sa.String(length=512), nullable=True),
        sa.Column("model_metadata_json", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('INVESTIGATOR', 'AGENT', 'SYSTEM')",
            name="ck_msg_role_valid",
        ),
        sa.CheckConstraint(
            "processing_status IN ('COMPLETED', 'FAILED', 'CANCELLED', "
            "'UNSUPPORTED', 'MODEL_UNAVAILABLE')",
            name="ck_msg_proc_status_valid",
        ),
        sa.UniqueConstraint("conversation_id", "idempotency_key", name="uq_msg_conv_idempotency"),
        sa.ForeignKeyConstraint(
            ["conversation_id", "case_id"],
            ["investigation_conversations.id", "investigation_conversations.case_id"],
            ondelete="CASCADE",
            name="fk_msg_conv_same_case",
        ),
        sa.ForeignKeyConstraint(
            ["agent_execution_id", "case_id"],
            ["agent_executions.id", "agent_executions.case_id"],
            ondelete="SET NULL",
            name="fk_msg_exec_same_case",
        ),
    )
    op.create_index(
        "ix_msg_case_conv_created",
        "investigation_messages",
        ["case_id", "conversation_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_msg_case_conv_created", table_name="investigation_messages")
    op.drop_table("investigation_messages")
    op.drop_index("ix_exec_case_created", table_name="agent_executions")
    op.drop_table("agent_executions")
    op.drop_index("ix_conv_case_updated", table_name="investigation_conversations")
    op.drop_table("investigation_conversations")
