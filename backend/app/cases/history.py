"""Case activity history & non-sensitive security audit integration.

Purpose:
    Separates immutable case-level investigation history (case_history_events) from
    security audit events (audit_events), while ensuring sensitive case descriptions
    never enter security audit logs or ordinary application logs.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.database.auth_models import UserModel
from app.database.case_models import CaseHistoryEventModel
from app.schemas.cases import CaseHistoryEventDTO
from app.security import ActorContext


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class CaseHistoryService:
    """Records immutable case activity history and paired security audit events."""

    def __init__(self, audit_service: AuditService | None = None) -> None:
        self._audit = audit_service or AuditService()

    def record_event(
        self,
        session: Session,
        *,
        case_id: str,
        actor: ActorContext,
        event_type: str,
        summary: str,
        changes: dict[str, Any] | None = None,
        audit_metadata: dict[str, Any] | None = None,
        result: str = "SUCCESS",
        occurred_at: datetime | None = None,
    ) -> CaseHistoryEventModel:
        """Append immutable case history entry and emit corresponding audit event."""
        ts = occurred_at or datetime.now(UTC)
        history_row = CaseHistoryEventModel(
            id=str(uuid.uuid4()),
            case_id=case_id,
            actor_id=actor.user_id,
            event_type=event_type,
            occurred_at=ts,
            summary=summary[:512],
            changes_json=json.dumps(changes or {}, sort_keys=True, ensure_ascii=True),
            result=result,
        )
        session.add(history_row)
        session.flush()

        # Security audit stores structural references only (never case description text).
        safe_meta = {"case_id": case_id, "history_event_id": history_row.id}
        if audit_metadata:
            safe_meta.update(audit_metadata)

        self._audit.record(
            session,
            AuditEventInput(
                event_type=event_type,
                result="SUCCESS" if result == "SUCCESS" else "FAILURE",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata=safe_meta,
            ),
        )
        return history_row

    def list_history_for_case(
        self, session: Session, *, case_id: str, limit: int = 100
    ) -> list[CaseHistoryEventDTO]:
        """Return immutable history entries for a single authorized case."""
        stmt = (
            select(CaseHistoryEventModel, UserModel.username)
            .join(UserModel, CaseHistoryEventModel.actor_id == UserModel.id)
            .where(CaseHistoryEventModel.case_id == case_id)
            .order_by(desc(CaseHistoryEventModel.occurred_at), desc(CaseHistoryEventModel.id))
            .limit(min(max(limit, 1), 200))
        )
        rows = session.execute(stmt).all()
        return [
            CaseHistoryEventDTO(
                id=ev.id,
                case_id=ev.case_id,
                actor_id=ev.actor_id,
                actor_username=username,
                event_type=ev.event_type,
                occurred_at=_as_utc(ev.occurred_at),
                summary=ev.summary,
                changes=json.loads(ev.changes_json),
                result=ev.result,
            )
            for ev, username in rows
        ]
