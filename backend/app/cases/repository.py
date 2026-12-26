"""Parameterized, case-isolated repository for Case Management.

Purpose:
    Centralizes all SQLAlchemy queries for cases, ensuring every list, search,
    count, and mutation scopes strictly to the authenticated actor's active
    case assignments and enforces optimistic concurrency control.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import asc, desc, func, or_, select, update
from sqlalchemy.orm import Session

from app.database.auth_models import UserModel
from app.database.case_models import CaseAssignmentModel, CaseModel
from app.schemas.cases import CaseSortField, CaseStatus, SortOrder


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class CaseFilterParams:
    """Validated query parameters for authorized case listing."""

    search: str | None = None
    status: CaseStatus | None = None
    police_station: str | None = None
    district: str | None = None
    incident_date_from: date | None = None
    incident_date_to: date | None = None
    sort_by: CaseSortField = "last_activity_at"
    sort_order: SortOrder = "desc"
    page: int = 1
    page_size: int = 20


class CaseRepository:
    """Data-access layer strictly scoping all case operations to authorized IO users."""

    def find_by_idempotency_key(
        self, session: Session, *, actor_id: str, idempotency_key: str
    ) -> CaseModel | None:
        return session.execute(
            select(CaseModel).where(
                CaseModel.created_by_id == actor_id,
                CaseModel.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()

    def exists_normalized_crime_key(
        self, session: Session, *, normalized_crime_key: str, exclude_case_id: str | None = None
    ) -> bool:
        stmt = select(CaseModel.id).where(CaseModel.normalized_crime_key == normalized_crime_key)
        if exclude_case_id is not None:
            stmt = stmt.where(CaseModel.id != exclude_case_id)
        return session.execute(stmt).scalar_one_or_none() is not None

    def get_creator_info(self, session: Session, user_id: str) -> tuple[str, str]:
        row = session.execute(
            select(UserModel.username, UserModel.display_name).where(UserModel.id == user_id)
        ).one()
        return row[0], row[1]

    def get_dashboard_counts_and_recent(
        self, session: Session, *, actor_id: str, recent_limit: int = 5
    ) -> tuple[dict[str, int], list[CaseModel]]:
        """Compute authorized status counts and recently accessed cases in SQL."""
        count_stmt = (
            select(CaseModel.status, func.count(CaseModel.id))
            .join(CaseAssignmentModel, CaseAssignmentModel.case_id == CaseModel.id)
            .where(
                CaseAssignmentModel.user_id == actor_id,
                CaseAssignmentModel.is_active.is_(True),
            )
            .group_by(CaseModel.status)
        )
        counts = {s.value: 0 for s in CaseStatus}
        for status_val, cnt in session.execute(count_stmt).all():
            counts[str(status_val)] = int(cnt)

        recent_stmt = (
            select(CaseModel)
            .join(CaseAssignmentModel, CaseAssignmentModel.case_id == CaseModel.id)
            .where(
                CaseAssignmentModel.user_id == actor_id,
                CaseAssignmentModel.is_active.is_(True),
            )
            .order_by(
                desc(func.coalesce(CaseModel.last_accessed_at, CaseModel.last_activity_at)),
                desc(CaseModel.created_at),
            )
            .limit(recent_limit)
        )
        recent = list(session.execute(recent_stmt).scalars().all())
        return counts, recent

    def list_authorized_cases(
        self, session: Session, *, actor_id: str, filters: CaseFilterParams
    ) -> tuple[list[CaseModel], int]:
        """Return paginated authorized cases and exact authorized total count."""
        base_stmt = (
            select(CaseModel)
            .join(CaseAssignmentModel, CaseAssignmentModel.case_id == CaseModel.id)
            .where(
                CaseAssignmentModel.user_id == actor_id,
                CaseAssignmentModel.is_active.is_(True),
            )
        )

        if filters.status is not None:
            base_stmt = base_stmt.where(CaseModel.status == filters.status.value)

        if filters.police_station:
            escaped = _escape_like(filters.police_station.strip().lower())
            base_stmt = base_stmt.where(
                func.lower(CaseModel.police_station).like(f"%{escaped}%", escape="\\")
            )

        if filters.district:
            escaped = _escape_like(filters.district.strip().lower())
            base_stmt = base_stmt.where(
                func.lower(CaseModel.district).like(f"%{escaped}%", escape="\\")
            )

        if filters.incident_date_from is not None:
            base_stmt = base_stmt.where(CaseModel.incident_date >= filters.incident_date_from)
        if filters.incident_date_to is not None:
            base_stmt = base_stmt.where(CaseModel.incident_date <= filters.incident_date_to)

        if filters.search:
            term = filters.search.strip()[:100].lower()
            if term:
                escaped = _escape_like(term)
                pattern = f"%{escaped}%"
                base_stmt = base_stmt.where(
                    or_(
                        func.lower(CaseModel.crime_number).like(pattern, escape="\\"),
                        func.lower(CaseModel.police_station).like(pattern, escape="\\"),
                        func.lower(CaseModel.district).like(pattern, escape="\\"),
                        func.lower(CaseModel.description).like(pattern, escape="\\"),
                    )
                )

        count_stmt = select(func.count()).select_from(base_stmt.subquery())
        total = int(session.execute(count_stmt).scalar_one())

        sort_map = {
            "last_activity_at": CaseModel.last_activity_at,
            "created_at": CaseModel.created_at,
            "updated_at": CaseModel.updated_at,
            "incident_date": CaseModel.incident_date,
            "crime_number": CaseModel.crime_number,
            "status": CaseModel.status,
        }
        sort_col = sort_map[filters.sort_by]
        order_expr = asc(sort_col) if filters.sort_order == "asc" else desc(sort_col)

        page = max(filters.page, 1)
        page_size = min(max(filters.page_size, 1), 50)
        offset = (page - 1) * page_size

        items_stmt = (
            base_stmt.order_by(order_expr, desc(CaseModel.id)).limit(page_size).offset(offset)
        )
        items = list(session.execute(items_stmt).scalars().all())
        return items, total

    def optimistic_update(
        self,
        session: Session,
        *,
        case_id: str,
        expected_version: int,
        values: dict[str, object],
    ) -> bool:
        """Atomically update case only if version matches expected_version."""
        update_values = {**values, "version": expected_version + 1}
        stmt = (
            update(CaseModel)
            .where(CaseModel.id == case_id, CaseModel.version == expected_version)
            .values(**update_values)
        )
        res = session.execute(stmt)
        session.flush()
        return int(res.rowcount or 0) == 1
