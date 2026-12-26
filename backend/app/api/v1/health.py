"""Version 1 health and readiness endpoints.

Endpoints:
    - GET /api/v1/health       : Combined liveness + dependency readiness summary
    - GET /api/v1/health/live  : Pure application liveness
    - GET /api/v1/health/ready : Strict dependency readiness (503 when DB is not ready)
"""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse

from app.schemas.health import HealthResponse, LivenessResponse
from app.services import HealthService

router = APIRouter(prefix="/health", tags=["health"])


def _get_health_service(request: Request) -> HealthService:
    return HealthService(
        settings=request.app.state.settings,
        db_manager=request.app.state.db_manager,
    )


@router.get("", response_model=HealthResponse)
async def read_health(request: Request) -> HealthResponse:
    """Return application liveness and non-sensitive database readiness."""
    return _get_health_service(request).get_health()


@router.get("/live", response_model=LivenessResponse)
async def read_liveness(request: Request) -> LivenessResponse:
    """Return application process liveness independent of external dependencies."""
    return _get_health_service(request).get_liveness()


@router.get("/ready", response_model=HealthResponse)
async def read_readiness(request: Request) -> JSONResponse:
    """Return 200 when dependencies are ready, or 503 when degraded."""
    report = _get_health_service(request).get_health()
    http_status = (
        status.HTTP_200_OK
        if report.readiness == "ready"
        else status.HTTP_503_SERVICE_UNAVAILABLE
    )
    return JSONResponse(status_code=http_status, content=report.model_dump())
