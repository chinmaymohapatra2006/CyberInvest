"""Tamper-evident authentication and account audit service interface & persistence.

Purpose:
    Provides an explicit AuditServiceProtocol and hash-chained append-only
    implementation in audit_events without storing passwords, hashes, tokens,
    or reset secrets.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.database.auth_models import AuditEventModel
from app.logging import sanitize_mapping

AuditResult = Literal["SUCCESS", "DENIED", "FAILURE"]
GENESIS_HASH = "0" * 64


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


@dataclass(frozen=True)
class AuditEventInput:
    """Validated audit event payload submitted by security/account services."""

    event_type: str
    result: AuditResult
    actor_id: str | None = None
    actor_role: str = "SYSTEM"
    attempted_username: str | None = None
    target_user_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuditRecordView:
    """Read-only view of an audit record safe for Admin inspection/export."""

    sequence_no: int
    occurred_at: datetime
    actor_id: str | None
    actor_role: str
    attempted_username: str | None
    event_type: str
    result: str
    target_user_id: str | None
    metadata: dict[str, Any]
    prev_hash: str
    entry_hash: str


@dataclass(frozen=True)
class AuditVerificationResult:
    """Outcome of sequential hash-chain verification."""

    valid: bool
    checked_count: int
    broken_sequence_no: int | None = None


class AuditServiceProtocol(Protocol):
    """Interface boundary so full Phase 4/5 audit can replace/extend persistence cleanly."""

    def record(self, session: Session, event: AuditEventInput) -> AuditRecordView: ...
    def query_events(
        self,
        session: Session,
        *,
        event_type: str | None = None,
        target_user_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditRecordView]: ...
    def verify_chain(self, session: Session) -> AuditVerificationResult: ...


def _compute_entry_hash(
    *,
    occurred_at_iso: str,
    actor_id: str | None,
    actor_role: str,
    attempted_username: str | None,
    event_type: str,
    result: str,
    target_user_id: str | None,
    metadata_json: str,
    prev_hash: str,
) -> str:
    canonical = json.dumps(
        {
            "occurred_at": occurred_at_iso,
            "actor_id": actor_id,
            "actor_role": actor_role,
            "attempted_username": attempted_username,
            "event_type": event_type,
            "result": result,
            "target_user_id": target_user_id,
            "metadata_json": metadata_json,
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditService:
    """Append-only hash-chained audit service for auth, sessions, and accounts."""

    def record(self, session: Session, event: AuditEventInput) -> AuditRecordView:
        """Append a sanitized, hash-chained audit record inside the active transaction."""
        last_hash_stmt = (
            select(AuditEventModel.entry_hash)
            .order_by(desc(AuditEventModel.sequence_no))
            .limit(1)
        )
        prev_hash = session.execute(last_hash_stmt).scalar_one_or_none() or GENESIS_HASH

        sanitized_meta = sanitize_mapping(event.metadata)
        metadata_json = json.dumps(sanitized_meta, sort_keys=True, ensure_ascii=True)
        now = datetime.now(UTC).replace(microsecond=0)
        occurred_iso = now.isoformat()

        entry_hash = _compute_entry_hash(
            occurred_at_iso=occurred_iso,
            actor_id=event.actor_id,
            actor_role=event.actor_role,
            attempted_username=event.attempted_username,
            event_type=event.event_type,
            result=event.result,
            target_user_id=event.target_user_id,
            metadata_json=metadata_json,
            prev_hash=prev_hash,
        )

        row = AuditEventModel(
            occurred_at=now,
            actor_id=event.actor_id,
            actor_role=event.actor_role,
            attempted_username=event.attempted_username,
            event_type=event.event_type,
            result=event.result,
            target_user_id=event.target_user_id,
            metadata_json=metadata_json,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )
        session.add(row)
        session.flush()
        return self._to_view(row)

    def query_events(
        self,
        session: Session,
        *,
        event_type: str | None = None,
        target_user_id: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditRecordView]:
        """Return recent audit records ordered newest-first."""
        stmt = select(AuditEventModel)
        if event_type:
            stmt = stmt.where(AuditEventModel.event_type == event_type)
        if target_user_id:
            stmt = stmt.where(AuditEventModel.target_user_id == target_user_id)
        stmt = (
            stmt.order_by(desc(AuditEventModel.sequence_no))
            .limit(min(max(limit, 1), 500))
            .offset(max(offset, 0))
        )
        rows = session.execute(stmt).scalars().all()
        return [self._to_view(row) for row in rows]

    def verify_chain(self, session: Session) -> AuditVerificationResult:
        """Verify sequential hash chain integrity across all recorded audit events."""
        stmt = select(AuditEventModel).order_by(asc(AuditEventModel.sequence_no))
        rows = session.execute(stmt).scalars().all()
        expected_prev = GENESIS_HASH
        for idx, row in enumerate(rows, start=1):
            if row.prev_hash != expected_prev:
                return AuditVerificationResult(
                    valid=False, checked_count=idx, broken_sequence_no=row.sequence_no
                )
            occurred_iso = _as_utc(row.occurred_at).replace(microsecond=0).isoformat()
            recomputed = _compute_entry_hash(
                occurred_at_iso=occurred_iso,
                actor_id=row.actor_id,
                actor_role=row.actor_role,
                attempted_username=row.attempted_username,
                event_type=row.event_type,
                result=row.result,
                target_user_id=row.target_user_id,
                metadata_json=row.metadata_json,
                prev_hash=row.prev_hash,
            )
            if recomputed != row.entry_hash:
                return AuditVerificationResult(
                    valid=False, checked_count=idx, broken_sequence_no=row.sequence_no
                )
            expected_prev = row.entry_hash
        return AuditVerificationResult(valid=True, checked_count=len(rows))

    @staticmethod
    def _to_view(row: AuditEventModel) -> AuditRecordView:
        return AuditRecordView(
            sequence_no=row.sequence_no,
            occurred_at=_as_utc(row.occurred_at),
            actor_id=row.actor_id,
            actor_role=row.actor_role,
            attempted_username=row.attempted_username,
            event_type=row.event_type,
            result=row.result,
            target_user_id=row.target_user_id,
            metadata=json.loads(row.metadata_json),
            prev_hash=row.prev_hash,
            entry_hash=row.entry_hash,
        )
