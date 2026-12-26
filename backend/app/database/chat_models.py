"""SQLAlchemy ORM models for Case-Scoped Investigation Chat & Agent Executions.

All tables enforce strict case isolation via composite foreign keys to cases(id),
investigation_conversations(id, case_id), and agent_executions(id, case_id).
Messages are append-only per case; Admin users are denied access by RBAC.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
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
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class InvestigationConversationModel(Base):
    """Single case-scoped investigation conversation thread."""

    __tablename__ = "investigation_conversations"
    __table_args__ = (
        UniqueConstraint("id", "case_id", name="uq_conv_id_case"),
        Index("ix_conv_case_updated", "case_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class AgentExecutionModel(Base):
    """Deterministic agent execution metadata scoped to one case & conversation."""

    __tablename__ = "agent_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')",
            name="ck_agent_exec_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_agent_exec_id_case"),
        ForeignKeyConstraint(
            ["conversation_id", "case_id"],
            ["investigation_conversations.id", "investigation_conversations.case_id"],
            ondelete="CASCADE",
            name="fk_exec_conv_same_case",
        ),
        Index("ix_exec_case_created", "case_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    conversation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    initiated_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    request_category: Mapped[str] = mapped_column(String(64), nullable=False)
    workflow_name: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="QUEUED")
    selected_tool_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tool_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    validated_params_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    response_type: Mapped[str] = mapped_column(String(48), nullable=False, default="PENDING")
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InvestigationMessageModel(Base):
    """Append-only case-scoped investigation message preserving original text & citations."""

    __tablename__ = "investigation_messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('INVESTIGATOR', 'AGENT', 'SYSTEM')",
            name="ck_msg_role_valid",
        ),
        CheckConstraint(
            "processing_status IN ('COMPLETED', 'FAILED', 'CANCELLED', "
            "'UNSUPPORTED', 'MODEL_UNAVAILABLE')",
            name="ck_msg_proc_status_valid",
        ),
        UniqueConstraint("conversation_id", "idempotency_key", name="uq_msg_conv_idempotency"),
        ForeignKeyConstraint(
            ["conversation_id", "case_id"],
            ["investigation_conversations.id", "investigation_conversations.case_id"],
            ondelete="CASCADE",
            name="fk_msg_conv_same_case",
        ),
        ForeignKeyConstraint(
            ["agent_execution_id", "case_id"],
            ["agent_executions.id", "agent_executions.case_id"],
            ondelete="SET NULL",
            name="fk_msg_exec_same_case",
        ),
        Index("ix_msg_case_conv_created", "case_id", "conversation_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    detected_language: Mapped[str] = mapped_column(String(16), nullable=False, default="unknown")
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    agent_execution_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    response_type: Mapped[str] = mapped_column(
        String(48), nullable=False, default="INVESTIGATOR_QUERY"
    )
    structured_payload_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_citations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    uncertainty_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    model_metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
