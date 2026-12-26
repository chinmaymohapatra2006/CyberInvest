"""Provider-neutral future local AI model boundary (Layer F).

Purpose:
    Preserves the strict architectural boundary defined in FUTURE_MODEL_INTEGRATION.md
    without importing any model SDK, loading weights, or faking AI responses.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ModelError(RuntimeError):
    """Base typed error raised by future ModelProvider adapters."""

    def __init__(self, error_code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.retryable = retryable


class ModelUnavailableError(ModelError):
    """Model runtime or verified weights are not loaded."""


class ModelTimeoutError(ModelError):
    """Model generation exceeded the configured timeout."""


class ModelCancelledError(ModelError):
    """Model generation was cancelled by the officer or task manager."""


class ModelSchemaValidationError(ModelError):
    """Model output failed strict JSON/schema validation."""


class ModelContextLimitError(ModelError):
    """Input prompt/context exceeded model context capacity."""


class ModelMetadata(BaseModel):
    """Identity and provenance of a locally hosted model artifact."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str
    version: str
    provider_type: str
    weights_sha256: str
    quantization: str | None = None
    license_name: str


class ModelCapabilities(BaseModel):
    """Declared runtime capabilities of a ModelProvider implementation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_context_tokens: int = Field(ge=1)
    max_output_tokens: int = Field(ge=1)
    supports_structured_json: bool
    supports_tool_proposals: bool
    supports_streaming: bool
    supports_cancellation: bool
    supported_languages: tuple[str, ...] = ("en", "ta", "ta-en")


class ModelHealthStatus(BaseModel):
    """Health/readiness status of an optional model runtime."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["READY", "LOADING", "UNAVAILABLE", "DEGRADED"]
    model_id: str | None = None
    memory_usage_mb: int | None = None
    detail: str


class ContextItem(BaseModel):
    """Single case-scoped, untrusted-data context block passed to a future model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_type: Literal[
        "CASE_SUMMARY", "EVIDENCE_EXCERPT", "NORMALIZED_RECORD", "TASK_RESULT"
    ]
    case_id: UUID
    source_ref: str
    content: str


class ToolDescriptor(BaseModel):
    """Read-only tool metadata exposed to a future model for proposing operations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    description: str
    parameters_json_schema: dict[str, Any]


class ModelRequest(BaseModel):
    """Standardized provider-neutral inference request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    request_id: UUID
    case_id: UUID
    task_id: UUID
    conversation_id: UUID | None = None
    language_hint: str | None = None
    system_instructions: str
    user_query: str
    context_items: list[ContextItem] = Field(default_factory=list)
    available_tools: list[ToolDescriptor] = Field(default_factory=list)
    max_output_tokens: int = Field(default=1024, ge=1, le=8192)
    timeout_ms: int = Field(default=30000, ge=500, le=300000)
    temperature: float = Field(default=0.0, ge=0.0, le=1.0)


class ToolProposal(BaseModel):
    """Untrusted structured tool proposal requiring full backend validation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    proposal_id: UUID
    tool_name: str
    arguments: dict[str, Any]
    rationale: str


class ModelResponse(BaseModel):
    """Standardized provider-neutral inference response."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    response_id: UUID
    request_id: UUID
    model_metadata: ModelMetadata
    assistant_message: str
    tool_proposals: list[ToolProposal] = Field(default_factory=list)
    finish_reason: Literal["STOP", "TOOL_PROPOSAL", "MAX_TOKENS", "CANCELLED"]
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    latency_ms: int = Field(ge=0)


class ModelProvider(Protocol):
    """Provider-neutral boundary implemented only in later AI model phases."""

    def get_metadata(self) -> ModelMetadata: ...
    def get_capabilities(self) -> ModelCapabilities: ...
    def health_check(self) -> ModelHealthStatus: ...
    def generate(self, request: ModelRequest) -> ModelResponse: ...
    def cancel(self, request_id: UUID) -> bool: ...
