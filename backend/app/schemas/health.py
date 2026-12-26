"""Health and readiness API schemas."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DatabaseDependencyStatus(BaseModel):
    """Non-sensitive database connectivity report."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["connected", "unavailable", "not_configured", "disabled"]
    detail: str = Field(..., min_length=1, max_length=256)


class DependenciesStatus(BaseModel):
    """Dependency readiness container."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    database: DatabaseDependencyStatus


class LivenessResponse(BaseModel):
    """Application-only liveness response (independent of DB state)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    liveness: Literal["alive"]
    application: str
    version: str


class HealthResponse(BaseModel):
    """Combined application liveness and dependency readiness response."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["ok", "degraded"]
    liveness: Literal["alive"]
    readiness: Literal["ready", "degraded"]
    application: str
    version: str
    environment: str
    dependencies: DependenciesStatus
