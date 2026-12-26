"""Interface boundaries for deterministic investigation tools and registry (Layer D)."""

from __future__ import annotations

from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ToolDefinition(BaseModel):
    """Metadata describing an approved deterministic investigation tool."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    version: str
    description: str
    required_permission: str
    requires_case_access: bool = True
    read_only_evidence: bool = True


class ToolExecutionResult(BaseModel):
    """Structured deterministic tool execution result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    tool_name: str
    case_id: UUID
    success: bool
    summary: dict[str, Any]


class DeterministicToolProtocol(Protocol):
    """Contract every deterministic Layer D investigation tool must implement."""

    def definition(self) -> ToolDefinition: ...
    def execute(self, *, case_id: UUID, params: dict[str, Any]) -> ToolExecutionResult: ...


class ToolRegistryProtocol(Protocol):
    """Contract for explicit static allowlist registration of approved tools."""

    def list_tools(self) -> tuple[ToolDefinition, ...]: ...
    def get_tool(self, name: str) -> DeterministicToolProtocol: ...
