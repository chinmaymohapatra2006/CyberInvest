"""Structured response contract separating deterministic data, citations, and notices."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agent.citations import EvidenceCitation

AgentResponseStatus = Literal[
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "UNSUPPORTED",
    "MODEL_UNAVAILABLE",
]

AgentResponseType = Literal[
    "DETERMINISTIC_RESULT",
    "CAPABILITY_NOTICE",
    "ERROR",
    "UNSUPPORTED_REQUEST",
]


class ToolExecutionReference(BaseModel):
    """Reference to the deterministic tool execution that produced results."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    execution_id: str
    tool_id: str
    tool_version: str
    duration_ms: int


class AgentErrorPayload(BaseModel):
    """Typed safe error details without stack traces or internal secrets."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    error_code: str
    message: str


class AgentResponseContract(BaseModel):
    """Canonical structured agent output returned to ConversationService and UI."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    response_id: str
    case_id: str
    conversation_id: str
    execution_id: str
    status: AgentResponseStatus
    response_type: AgentResponseType
    is_deterministic_only: bool = True
    displayable_content: str
    deterministic_data: dict[str, Any] | None = None
    evidence_citations: list[EvidenceCitation] = Field(default_factory=list)
    tool_execution_ref: ToolExecutionReference | None = None
    warnings: list[str] = Field(default_factory=list)
    uncertainty_indicators: list[str] = Field(default_factory=list)
    error: AgentErrorPayload | None = None
    model_metadata: dict[str, Any] | None = None
