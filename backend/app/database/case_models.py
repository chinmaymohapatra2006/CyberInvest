"""SQLAlchemy ORM models for CyberInvest AI Case Management and Case Isolation.

Kept strictly separate from authentication/session models (auth_models.py)
and future evidence-processing tables.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class CaseModel(Base):
    """Core investigation case metadata with optimistic concurrency control."""

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN', 'UNDER_INVESTIGATION', 'ON_HOLD', 'CLOSED')",
            name="ck_cases_status_valid",
        ),
        CheckConstraint("version >= 1", name="ck_cases_version_positive"),
        UniqueConstraint("normalized_crime_key", name="uq_cases_station_district_crime_no"),
        UniqueConstraint(
            "created_by_id",
            "idempotency_key",
            name="uq_cases_creator_idempotency",
        ),
        Index("ix_cases_assigned_status", "assigned_io_id", "status"),
        Index("ix_cases_assigned_activity", "assigned_io_id", "last_activity_at"),
        Index("ix_cases_assigned_district_station", "assigned_io_id", "district", "police_station"),
        Index("ix_cases_assigned_incident_date", "assigned_io_id", "incident_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    crime_number: Mapped[str] = mapped_column(String(64), nullable=False)
    incident_date: Mapped[date] = mapped_column(Date, nullable=False)
    police_station: Mapped[str] = mapped_column(String(128), nullable=False)
    district: Mapped[str] = mapped_column(String(128), nullable=False)
    normalized_crime_key: Mapped[str] = mapped_column(String(320), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")

    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_io_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    last_activity_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    last_accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CaseAssignmentModel(Base):
    """Explicit case-to-IO authorization boundary table."""

    __tablename__ = "case_assignments"
    __table_args__ = (
        CheckConstraint(
            "assignment_role IN ('LEAD_IO', 'ASSIGNED_IO')",
            name="ck_case_assignments_role_valid",
        ),
        UniqueConstraint("case_id", "user_id", name="uq_case_assignments_case_user"),
        Index("ix_case_assignments_user_active", "user_id", "is_active", "case_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    assignment_role: Mapped[str] = mapped_column(String(24), nullable=False, default="LEAD_IO")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class CaseHistoryEventModel(Base):
    """Append-only case activity history ledger (distinct from security audit logs)."""

    __tablename__ = "case_history_events"
    __table_args__ = (
        CheckConstraint(
            "result IN ('SUCCESS', 'DENIED', 'FAILURE')",
            name="ck_case_history_result_valid",
        ),
        Index("ix_case_history_case_occurred", "case_id", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    summary: Mapped[str] = mapped_column(String(512), nullable=False)
    changes_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    result: Mapped[str] = mapped_column(String(16), nullable=False, default="SUCCESS")
