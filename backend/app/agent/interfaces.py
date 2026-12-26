"""Interface boundaries for future deterministic agent orchestration (Layer C).

Keeps AgentController, WorkflowOrchestrator, and TaskManager responsibilities
explicitly separated and completely independent of any LLM provider SDK.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TaskState(str, Enum):
    """Lifecycle states for deterministic investigation tasks."""

    PENDING = "PENDING"
    VALIDATING = "VALIDATING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    INTERRUPTED = "INTERRUPTED"


class TaskDescriptor(BaseModel):
    """Read-only summary of a task's status."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: UUID
    case_id: UUID
    workflow_name: str
    state: TaskState


class AgentControllerProtocol(Protocol):
    """Boundary for future case-scoped deterministic workflow dispatch."""

    def submit_workflow(
        self,
        *,
        actor_id: UUID,
        case_id: UUID,
        workflow_name: str,
        params: dict[str, Any],
    ) -> TaskDescriptor: ...


class WorkflowOrchestratorProtocol(Protocol):
    """Boundary for executing multi-step deterministic tool pipelines."""

    def list_workflows(self) -> tuple[str, ...]: ...


class TaskManagerProtocol(Protocol):
    """Boundary for pause, resume, cancellation, and status tracking."""

    def get_status(self, task_id: UUID) -> TaskDescriptor: ...
    def pause(self, task_id: UUID) -> TaskDescriptor: ...
    def resume(self, task_id: UUID) -> TaskDescriptor: ...
    def cancel(self, task_id: UUID) -> TaskDescriptor: ...
