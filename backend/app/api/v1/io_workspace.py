"""IO-only workspace and protected investigation boundaries.

Enforces backend RBAC denying ADMIN access to all investigation routes while
honestly reporting unimplemented downstream case/evidence/chat/report features
as HTTP 501 NOT_IMPLEMENTED for authorized IO users.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.dependencies import require_permission
from app.exceptions import NotImplementedAppError
from app.schemas.auth import IoDashboardSummaryResponse
from app.security import ActorContext, Permission

router = APIRouter(prefix="/io", tags=["io-workspace"])


@router.get("/dashboard", response_model=IoDashboardSummaryResponse)
def read_io_dashboard(
    actor: ActorContext = Depends(require_permission(Permission.IO_WORKSPACE)),
) -> IoDashboardSummaryResponse:
    """Authorized IO dashboard summary (ADMIN strictly denied with 403)."""
    return IoDashboardSummaryResponse(
        officer_username=actor.username,
        officer_display_name=actor.display_name,
        role=actor.role,
        case_module_status="ACTIVE",
        evidence_module_status="ACTIVE",
        chat_module_status="NOT_IMPLEMENTED",
        reports_module_status="NOT_IMPLEMENTED",
    )


@router.get("/cases")
def cases_boundary(
    _actor: ActorContext = Depends(require_permission(Permission.CASE_ACCESS)),
) -> dict[str, str]:
    """Legacy IO case boundary pointer; active Case API lives at /api/v1/cases."""
    return {"cases_api": "/api/v1/cases", "status": "ACTIVE"}


@router.get("/evidence")
def evidence_boundary(
    _actor: ActorContext = Depends(require_permission(Permission.EVIDENCE_PROCESS)),
) -> dict[str, str]:
    """Protected evidence boundary pointer; active API is /api/v1/cases/{case_id}/evidence."""
    return {"evidence_api": "/api/v1/cases/{case_id}/evidence", "status": "ACTIVE"}


@router.get("/chat")
def chat_boundary(
    _actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
) -> None:
    """Protected investigation-chat boundary (returns 403 to ADMIN, 501 to IO)."""
    raise NotImplementedAppError("Investigation chat is not implemented in this phase.")


@router.get("/reports")
def reports_boundary(
    _actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
) -> None:
    """Protected report-generation boundary (returns 403 to ADMIN, 501 to IO)."""
    raise NotImplementedAppError(
        "Investigation report generation is not implemented in this phase."
    )
