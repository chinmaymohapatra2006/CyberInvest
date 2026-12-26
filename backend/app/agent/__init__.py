"""Deterministic AI Agent System boundary contracts (Layer C).

Note:
    This package intentionally defines interfaces only during the foundation stage.
    The full deterministic controller, task persistence, and investigation tools
    are implemented in later phases without generic autonomous-agent frameworks
    or language-model dependencies.
"""

from app.agent.citations import EvidenceCitation, EvidenceCitationService
from app.agent.context import AgentExecutionContext
from app.agent.controller import DeterministicAgentController
from app.agent.executor import ToolExecutionService
from app.agent.interfaces import (
    AgentControllerProtocol,
    TaskManagerProtocol,
    TaskState,
    WorkflowOrchestratorProtocol,
)
from app.agent.permissions import ToolPermissionValidator
from app.agent.registry import ControlledToolRegistry, RegisteredToolSpec, UnknownToolError
from app.agent.response_contract import AgentResponseContract
from app.agent.tools import build_default_tool_registry
from app.agent.tools_boundary import (
    DeterministicToolProtocol,
    ToolDefinition,
    ToolExecutionResult,
    ToolRegistryProtocol,
)

__all__ = [
    "AgentControllerProtocol",
    "AgentExecutionContext",
    "AgentResponseContract",
    "ControlledToolRegistry",
    "DeterministicAgentController",
    "DeterministicToolProtocol",
    "EvidenceCitation",
    "EvidenceCitationService",
    "RegisteredToolSpec",
    "TaskManagerProtocol",
    "TaskState",
    "ToolDefinition",
    "ToolExecutionResult",
    "ToolExecutionService",
    "ToolPermissionValidator",
    "ToolRegistryProtocol",
    "UnknownToolError",
    "WorkflowOrchestratorProtocol",
    "build_default_tool_registry",
]
