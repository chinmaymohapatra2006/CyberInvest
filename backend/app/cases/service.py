"""Core Case Management business logic with strict isolation and concurrency safety."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cases.authorization import CaseAuthorizationService
from app.cases.history import CaseHistoryService
from app.cases.repository import CaseFilterParams, CaseRepository
from app.cases.status_policy import (
    validate_editable,
    validate_reopen,
    validate_status_transition,
)
from app.database.case_models import CaseAssignmentModel, CaseModel
from app.exceptions import ConflictAppError, ValidationAppError
from app.schemas.cases import (
    CaseCreateRequest,
    CaseDashboardSummaryDTO,
    CaseDetailDTO,
    CaseListResponse,
    CaseReopenRequest,
    CaseStatus,
    CaseStatusChangeRequest,
    CaseSummaryDTO,
    CaseUpdateRequest,
    build_normalized_crime_key,
)
from app.security import ActorContext


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


class CaseService:
    """Orchestrates authorized IO case creation, queries, updates, status, and history."""

    def __init__(
        self,
        *,
        repository: CaseRepository | None = None,
        authz_service: CaseAuthorizationService | None = None,
        history_service: CaseHistoryService | None = None,
    ) -> None:
        self._repo = repository or CaseRepository()
        self._authz = authz_service or CaseAuthorizationService()
        self._history = history_service or CaseHistoryService()

    def get_dashboard_summary(
        self, session: Session, actor: ActorContext
    ) -> CaseDashboardSummaryDTO:
        """Return authorized case status counts and recent cases for IO dashboard."""
        self._authz.authorize_io_case_capability(session, actor)
        counts, recent = self._repo.get_dashboard_counts_and_recent(
            session, actor_id=actor.user_id, recent_limit=5
        )
        total = sum(counts.values())
        return CaseDashboardSummaryDTO(
            total_cases=total,
            open_cases=counts[CaseStatus.OPEN.value],
            under_investigation_cases=counts[CaseStatus.UNDER_INVESTIGATION.value],
            on_hold_cases=counts[CaseStatus.ON_HOLD.value],
            closed_cases=counts[CaseStatus.CLOSED.value],
            recent_cases=[self._to_summary(row) for row in recent],
        )

    def create_case(
        self,
        session: Session,
        actor: ActorContext,
        payload: CaseCreateRequest,
    ) -> tuple[CaseDetailDTO, bool]:
        """Create a new case atomically; returns (CaseDetailDTO, created_new)."""
        self._authz.authorize_io_case_capability(session, actor)

        norm_key = build_normalized_crime_key(
            district=payload.district,
            police_station=payload.police_station,
            crime_number=payload.crime_number,
        )

        if payload.idempotency_key:
            existing = self._repo.find_by_idempotency_key(
                session,
                actor_id=actor.user_id,
                idempotency_key=payload.idempotency_key,
            )
            if existing is not None:
                if existing.normalized_crime_key != norm_key:
                    raise ConflictAppError(
                        error_code="IDEMPOTENCY_KEY_REUSED",
                        message="Idempotency key was already used for a different case.",
                    )
                return self._build_detail(session, existing), False

        if self._repo.exists_normalized_crime_key(session, normalized_crime_key=norm_key):
            raise ConflictAppError(
                error_code="DUPLICATE_CASE_CRIME_NUMBER",
                message=(
                    "A case with this crime number already exists for the specified "
                    "police station and district."
                ),
            )

        now = datetime.now(UTC)
        case_id = str(uuid.uuid4())
        case_row = CaseModel(
            id=case_id,
            crime_number=payload.crime_number,
            incident_date=payload.incident_date,
            police_station=payload.police_station,
            district=payload.district,
            normalized_crime_key=norm_key,
            description=payload.description,
            status=CaseStatus.OPEN.value,
            created_by_id=actor.user_id,
            assigned_io_id=actor.user_id,
            version=1,
            idempotency_key=payload.idempotency_key,
            created_at=now,
            updated_at=now,
            last_activity_at=now,
            last_accessed_at=now,
        )
        assignment = CaseAssignmentModel(
            id=str(uuid.uuid4()),
            case_id=case_id,
            user_id=actor.user_id,
            assignment_role="LEAD_IO",
            is_active=True,
            assigned_at=now,
        )
        session.add(case_row)
        session.add(assignment)

        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise ConflictAppError(
                error_code="CASE_CONFLICT",
                message=(
                    "Case could not be created due to a duplicate crime number or retry conflict."
                ),
            ) from exc

        self._history.record_event(
            session,
            case_id=case_id,
            actor=actor,
            event_type="CASE_CREATED",
            summary=f"Case {payload.crime_number} created in status OPEN.",
            changes={
                "crime_number": payload.crime_number,
                "police_station": payload.police_station,
                "district": payload.district,
                "incident_date": payload.incident_date.isoformat(),
                "status": CaseStatus.OPEN.value,
            },
            audit_metadata={"crime_number": payload.crime_number},
            occurred_at=now,
        )
        return self._build_detail(session, case_row), True

    def list_cases(
        self,
        session: Session,
        actor: ActorContext,
        filters: CaseFilterParams,
    ) -> CaseListResponse:
        """List paginated cases strictly scoped to the authenticated IO."""
        self._authz.authorize_io_case_capability(session, actor)
        if (
            filters.incident_date_from is not None
            and filters.incident_date_to is not None
            and filters.incident_date_from > filters.incident_date_to
        ):
            raise ValidationAppError(
                "incident_date_from cannot be later than incident_date_to."
            )

        items, total = self._repo.list_authorized_cases(
            session, actor_id=actor.user_id, filters=filters
        )
        page_size = min(max(filters.page_size, 1), 50)
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        return CaseListResponse(
            items=[self._to_summary(row) for row in items],
            total=total,
            page=max(filters.page, 1),
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_case_detail(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
    ) -> CaseDetailDTO:
        """Verify authorization, record access timestamp/history, and return safe detail."""
        case_row = self._authz.authorize_case_access(session, actor, case_id)
        now = datetime.now(UTC)
        case_row.last_accessed_at = now
        session.flush()

        self._history.record_event(
            session,
            case_id=case_row.id,
            actor=actor,
            event_type="CASE_ACCESSED",
            summary="Case record viewed by authorized officer.",
            changes={},
            occurred_at=now,
        )
        return self._build_detail(session, case_row)

    def update_case(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        payload: CaseUpdateRequest,
    ) -> CaseDetailDTO:
        """Update permitted case fields with closed-case guard and optimistic locking."""
        case_row = self._authz.authorize_case_access(session, actor, case_id)
        validate_editable(CaseStatus(case_row.status))

        updates: dict[str, Any] = {}
        previous_vals: dict[str, Any] = {}
        updated_vals: dict[str, Any] = {}

        field_candidates = {
            "crime_number": payload.crime_number,
            "incident_date": payload.incident_date,
            "police_station": payload.police_station,
            "district": payload.district,
            "description": payload.description,
        }
        for key, new_val in field_candidates.items():
            if new_val is not None:
                old_val = getattr(case_row, key)
                if old_val != new_val:
                    updates[key] = new_val
                    previous_vals[key] = (
                        old_val.isoformat() if hasattr(old_val, "isoformat") else old_val
                    )
                    updated_vals[key] = (
                        new_val.isoformat() if hasattr(new_val, "isoformat") else new_val
                    )

        if not updates:
            raise ValidationAppError("No modified fields were provided.")

        new_crime_no = updates.get("crime_number", case_row.crime_number)
        new_station = updates.get("police_station", case_row.police_station)
        new_district = updates.get("district", case_row.district)
        new_norm_key = build_normalized_crime_key(
            district=str(new_district),
            police_station=str(new_station),
            crime_number=str(new_crime_no),
        )
        if new_norm_key != case_row.normalized_crime_key:
            if self._repo.exists_normalized_crime_key(
                session, normalized_crime_key=new_norm_key, exclude_case_id=case_row.id
            ):
                raise ConflictAppError(
                    error_code="DUPLICATE_CASE_CRIME_NUMBER",
                    message=(
                        "Another case already uses this crime number in the specified "
                        "police station and district."
                    ),
                )
            updates["normalized_crime_key"] = new_norm_key

        now = datetime.now(UTC)
        updates["updated_at"] = now
        updates["last_activity_at"] = now

        applied = self._repo.optimistic_update(
            session,
            case_id=case_row.id,
            expected_version=payload.expected_version,
            values=updates,
        )
        if not applied:
            session.rollback()
            raise ConflictAppError(
                error_code="CASE_VERSION_CONFLICT",
                message="Case was modified concurrently. Reload the case and retry.",
            )

        session.refresh(case_row)
        changed_fields = sorted(updated_vals.keys())
        self._history.record_event(
            session,
            case_id=case_row.id,
            actor=actor,
            event_type="CASE_UPDATED",
            summary=f"Updated case fields: {', '.join(changed_fields)}.",
            changes={"previous": previous_vals, "updated": updated_vals},
            audit_metadata={"fields_changed": changed_fields},
            occurred_at=now,
        )
        return self._build_detail(session, case_row)

    def change_status(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        payload: CaseStatusChangeRequest,
    ) -> CaseDetailDTO:
        """Transition case status according to status_policy with concurrency check."""
        case_row = self._authz.authorize_case_access(session, actor, case_id)
        old_status = CaseStatus(case_row.status)
        new_status = validate_status_transition(old_status, payload.new_status)

        now = datetime.now(UTC)
        applied = self._repo.optimistic_update(
            session,
            case_id=case_row.id,
            expected_version=payload.expected_version,
            values={
                "status": new_status.value,
                "updated_at": now,
                "last_activity_at": now,
            },
        )
        if not applied:
            session.rollback()
            raise ConflictAppError(
                error_code="CASE_VERSION_CONFLICT",
                message="Case was modified concurrently. Reload the case and retry.",
            )

        session.refresh(case_row)
        cleaned_reason = (payload.reason or "").strip()
        changes: dict[str, Any] = {
            "previous_status": old_status.value,
            "new_status": new_status.value,
        }
        if cleaned_reason:
            changes["reason"] = cleaned_reason

        self._history.record_event(
            session,
            case_id=case_row.id,
            actor=actor,
            event_type="STATUS_CHANGED",
            summary=f"Status changed from {old_status.value} to {new_status.value}.",
            changes=changes,
            audit_metadata={
                "previous_status": old_status.value,
                "new_status": new_status.value,
            },
            occurred_at=now,
        )
        return self._build_detail(session, case_row)

    def reopen_case(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        payload: CaseReopenRequest,
    ) -> CaseDetailDTO:
        """Explicitly reopen a CLOSED case with mandatory reason, actor, and timestamp."""
        case_row = self._authz.authorize_case_access(session, actor, case_id)
        old_status = CaseStatus(case_row.status)
        target_status = validate_reopen(old_status, payload.target_status, payload.reason)

        now = datetime.now(UTC)
        applied = self._repo.optimistic_update(
            session,
            case_id=case_row.id,
            expected_version=payload.expected_version,
            values={
                "status": target_status.value,
                "updated_at": now,
                "last_activity_at": now,
            },
        )
        if not applied:
            session.rollback()
            raise ConflictAppError(
                error_code="CASE_VERSION_CONFLICT",
                message="Case was modified concurrently. Reload the case and retry.",
            )

        session.refresh(case_row)
        self._history.record_event(
            session,
            case_id=case_row.id,
            actor=actor,
            event_type="CASE_REOPENED",
            summary=(
                f"Case reopened from CLOSED to {target_status.value} "
                f"by {actor.username}."
            ),
            changes={
                "previous_status": old_status.value,
                "new_status": target_status.value,
                "reason": payload.reason,
                "reopened_by": actor.username,
            },
            audit_metadata={"new_status": target_status.value},
            occurred_at=now,
        )
        return self._build_detail(session, case_row)

    def _build_detail(self, session: Session, row: CaseModel) -> CaseDetailDTO:
        creator_username, creator_display = self._repo.get_creator_info(
            session, row.created_by_id
        )
        history = self._history.list_history_for_case(session, case_id=row.id)
        return CaseDetailDTO(
            id=row.id,
            crime_number=row.crime_number,
            incident_date=row.incident_date,
            police_station=row.police_station,
            district=row.district,
            description=row.description,
            status=CaseStatus(row.status),
            version=row.version,
            created_by_id=row.created_by_id,
            created_by_username=creator_username,
            created_by_display_name=creator_display,
            assigned_io_id=row.assigned_io_id,
            created_at=_as_utc(row.created_at),
            updated_at=_as_utc(row.updated_at),
            last_activity_at=_as_utc(row.last_activity_at),
            last_accessed_at=_as_utc_opt(row.last_accessed_at),
            history=history,
        )

    @staticmethod
    def _to_summary(row: CaseModel) -> CaseSummaryDTO:
        return CaseSummaryDTO(
            id=row.id,
            crime_number=row.crime_number,
            incident_date=row.incident_date,
            police_station=row.police_station,
            district=row.district,
            status=CaseStatus(row.status),
            version=row.version,
            created_at=_as_utc(row.created_at),
            updated_at=_as_utc(row.updated_at),
            last_activity_at=_as_utc(row.last_activity_at),
            last_accessed_at=_as_utc_opt(row.last_accessed_at),
        )
