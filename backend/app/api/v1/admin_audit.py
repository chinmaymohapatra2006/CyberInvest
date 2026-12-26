"""Admin-only authentication and account audit log viewing & export endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_permission
from app.audit import AuditService
from app.database import get_db_session
from app.schemas.auth import AuditEventDTO, AuditListResponse
from app.security import ActorContext, Permission

router = APIRouter(prefix="/admin/audit", tags=["admin-audit"])


@router.get("/events", response_model=AuditListResponse)
def list_audit_events(
    event_type: str | None = Query(default=None, max_length=64),
    target_user_id: str | None = Query(default=None, max_length=36),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db_session),
    _actor: ActorContext = Depends(require_permission(Permission.AUDIT_VIEW)),
) -> AuditListResponse:
    audit_svc = AuditService()
    verification = audit_svc.verify_chain(db)
    events = audit_svc.query_events(
        db,
        event_type=event_type,
        target_user_id=target_user_id,
        limit=limit,
        offset=offset,
    )
    return AuditListResponse(
        chain_valid=verification.valid,
        checked_count=verification.checked_count,
        broken_sequence_no=verification.broken_sequence_no,
        events=[
            AuditEventDTO(
                sequence_no=ev.sequence_no,
                occurred_at=ev.occurred_at,
                actor_id=ev.actor_id,
                actor_role=ev.actor_role,
                attempted_username=ev.attempted_username,
                event_type=ev.event_type,
                result=ev.result,
                target_user_id=ev.target_user_id,
                metadata=ev.metadata,
                prev_hash=ev.prev_hash,
                entry_hash=ev.entry_hash,
            )
            for ev in events
        ],
    )


@router.get("/export")
def export_audit_events(
    db: Session = Depends(get_db_session),
    _actor: ActorContext = Depends(require_permission(Permission.AUDIT_EXPORT)),
) -> Response:
    audit_svc = AuditService()
    verification = audit_svc.verify_chain(db)
    events = audit_svc.query_events(db, limit=500, offset=0)
    payload = {
        "chain_valid": verification.valid,
        "checked_count": verification.checked_count,
        "broken_sequence_no": verification.broken_sequence_no,
        "events": [
            {
                "sequence_no": ev.sequence_no,
                "occurred_at": ev.occurred_at.isoformat(),
                "actor_id": ev.actor_id,
                "actor_role": ev.actor_role,
                "attempted_username": ev.attempted_username,
                "event_type": ev.event_type,
                "result": ev.result,
                "target_user_id": ev.target_user_id,
                "metadata": ev.metadata,
                "prev_hash": ev.prev_hash,
                "entry_hash": ev.entry_hash,
            }
            for ev in events
        ],
    }
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="cyberinvest_audit_export.json"'},
    )
