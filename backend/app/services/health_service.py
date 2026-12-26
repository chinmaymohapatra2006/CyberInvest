"""Health and readiness evaluation service.

Purpose:
    Separates application liveness (the FastAPI process is serving requests)
    from dependency readiness (whether the configured PostgreSQL database responds).
"""

from __future__ import annotations

from app.config import AppSettings
from app.database import DatabaseManager
from app.schemas.health import (
    DatabaseDependencyStatus,
    DependenciesStatus,
    HealthResponse,
    LivenessResponse,
)


class HealthService:
    """Computes safe liveness and readiness views without exposing secrets."""

    def __init__(self, settings: AppSettings, db_manager: DatabaseManager) -> None:
        self._settings = settings
        self._db_manager = db_manager

    def get_liveness(self) -> LivenessResponse:
        """Return pure process liveness independent of external dependencies."""
        return LivenessResponse(
            liveness="alive",
            application=self._settings.app_name,
            version=self._settings.app_version,
        )

    def get_health(self) -> HealthResponse:
        """Return combined liveness and dependency readiness summary."""
        db_result = self._db_manager.check_connectivity()
        is_ready = db_result.status == "connected"
        return HealthResponse(
            status="ok" if is_ready else "degraded",
            liveness="alive",
            readiness="ready" if is_ready else "degraded",
            application=self._settings.app_name,
            version=self._settings.app_version,
            environment=self._settings.env.value,
            dependencies=DependenciesStatus(
                database=DatabaseDependencyStatus(
                    status=db_result.status,
                    detail=db_result.detail,
                )
            ),
        )
