"""Controlled deterministic tool allowlist registry with schema & bounds enforcement."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.agent.citations import EvidenceCitation
from app.agent.context import AgentExecutionContext
from app.security import Permission


class ToolExecutionError(RuntimeError):
    """Raised when a deterministic tool fails validation, permission, or runtime execution."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(message)
        self.error_code = error_code


class UnknownToolError(KeyError):
    """Raised when a requested tool_id is not present in the static allowlist registry."""


@dataclass(frozen=True)
class ToolHandlerOutput:
    """Internal output returned by a registered tool handler."""

    summary_text: str
    structured_data: dict[str, Any]
    citations: list[EvidenceCitation]
    warnings: list[str]


ToolCallable = Callable[
    [Any, AgentExecutionContext, BaseModel],
    ToolHandlerOutput,
]


@dataclass(frozen=True)
class RegisteredToolSpec:
    """Immutable metadata and validation contract for an approved deterministic tool."""

    tool_id: str
    name: str
    version: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    required_permission: Permission
    requires_case_access: bool
    timeout_seconds: float
    max_items_limit: int
    handler: ToolCallable


class ControlledToolRegistry:
    """Static allowlist registry rejecting unknown, dynamic, or arbitrary tools."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredToolSpec] = {}

    def register(self, spec: RegisteredToolSpec) -> None:
        if spec.tool_id in self._tools:
            raise ValueError(f"Tool '{spec.tool_id}' is already registered.")
        self._tools[spec.tool_id] = spec

    def has_tool(self, tool_id: str) -> bool:
        return tool_id in self._tools

    def get_spec(self, tool_id: str) -> RegisteredToolSpec:
        if tool_id not in self._tools:
            raise UnknownToolError(
                f"Tool '{tool_id}' is not registered in the approved tool allowlist."
            )
        return self._tools[tool_id]

    def list_specs(self) -> tuple[RegisteredToolSpec, ...]:
        return tuple(self._tools.values())
