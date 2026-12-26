"""Bounded execution context for deterministic agent orchestration."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field

from app.security import ActorContext


@dataclass
class AgentExecutionContext:
    """Case-scoped, identity-bound runtime context with timeout & cooperative cancel."""

    actor: ActorContext
    case_id: str
    crime_number: str
    conversation_id: str
    execution_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timeout_seconds: float = 15.0
    cancel_event: threading.Event = field(default_factory=threading.Event)
    started_perf: float = field(default_factory=time.perf_counter)

    def is_cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def is_timed_out(self) -> bool:
        return (time.perf_counter() - self.started_perf) > self.timeout_seconds

    def elapsed_ms(self) -> int:
        return max(0, int((time.perf_counter() - self.started_perf) * 1000))
