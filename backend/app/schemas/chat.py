"""Pydantic schemas for Investigation Chat, Tool Catalog, Model Status, and Agent Responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agent.citations import EvidenceCitation
from app.agent.response_contract import AgentResponseContract, AgentResponseStatus


class ModelStatusResponse(BaseModel):
    """Provider-neutral model readiness indicator."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["READY", "LOADING", "UNAVAILABLE", "DEGRADED"]
    model_id: str | None
    version: str
    provider_type: str
    detail: str
    supports_tool_proposals: bool
    supported_languages: list[str]


class RegisteredToolDescriptorDTO(BaseModel):
    """Read-only descriptor of an approved deterministic tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_id: str
    name: str
    version: str
    description: str
    required_permission: str
    requires_case_access: bool
    timeout_seconds: float
    input_schema: dict[str, Any]


class ConversationCreateRequest(BaseModel):
    """Create a new case-scoped investigation conversation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(default="", max_length=200)


class ConversationDTO(BaseModel):
    """Case-scoped conversation metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    created_by_id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class MessageSubmitRequest(BaseModel):
    """Investigator query/command submission with optional idempotency key."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    message_text: str = Field(..., min_length=1, max_length=4000)
    requested_tool: str | None = Field(default=None, max_length=64)
    tool_arguments: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=64)


class MessageDTO(BaseModel):
    """Stored message preserving verbatim text, provenance citations, and metadata."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    conversation_id: str
    case_id: str
    user_id: str
    role: Literal["INVESTIGATOR", "AGENT", "SYSTEM"]
    original_text: str
    detected_language: str
    processing_status: AgentResponseStatus
    agent_execution_id: str | None
    response_type: str
    structured_payload: dict[str, Any] | None
    evidence_citations: list[EvidenceCitation]
    warnings: list[str]
    uncertainty_notes: str | None
    model_metadata: dict[str, Any] | None
    created_at: datetime


class AgentExecutionDTO(BaseModel):
    """Deterministic agent execution audit summary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    conversation_id: str
    initiated_by_id: str
    request_category: str
    workflow_name: str
    status: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"]
    selected_tool_id: str | None
    tool_version: str | None
    response_type: str
    duration_ms: int
    error_code: str | None
    error_message: str | None
    cancel_requested: bool
    created_at: datetime
    completed_at: datetime | None


class ChatSubmitResponse(BaseModel):
    """Turn output containing preserved IO message, agent message, and structured contract."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    user_message: MessageDTO
    agent_message: MessageDTO
    response: AgentResponseContract | None = None
