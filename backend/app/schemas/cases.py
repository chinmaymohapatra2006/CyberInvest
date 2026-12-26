"""Strict Pydantic request/response schemas and normalization for Case Management."""

from __future__ import annotations

import re
from datetime import date, datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CRIME_NUMBER_RE = re.compile(r"^[A-Z0-9][A-Z0-9/_-]{1,63}$")
IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
MIN_INCIDENT_DATE = date(1970, 1, 1)


def normalize_collapse_spaces(value: str) -> str:
    """Trim and collapse consecutive internal whitespace."""
    return " ".join(value.strip().split())


def normalize_crime_number(value: str) -> str:
    """Trim and uppercase crime number, validating permitted characters."""
    cleaned = value.strip().upper()
    if not CRIME_NUMBER_RE.match(cleaned):
        raise ValueError(
            "Crime number must be 2-64 characters using A-Z, 0-9, '/', '-', or '_'."
        )
    return cleaned


def build_normalized_crime_key(
    *, district: str, police_station: str, crime_number: str
) -> str:
    """Deterministic uniqueness key scoping crime number to police station and district."""
    return (
        f"{district.strip().lower()}|"
        f"{police_station.strip().lower()}|"
        f"{crime_number.strip().upper()}"
    )


class CaseStatus(str, Enum):
    """Supported case lifecycle statuses."""

    OPEN = "OPEN"
    UNDER_INVESTIGATION = "UNDER_INVESTIGATION"
    ON_HOLD = "ON_HOLD"
    CLOSED = "CLOSED"


CaseSortField = Literal[
    "last_activity_at",
    "created_at",
    "updated_at",
    "incident_date",
    "crime_number",
    "status",
]
SortOrder = Literal["asc", "desc"]


class CaseCreateRequest(BaseModel):
    """Validated payload for creating a new investigation case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    crime_number: str = Field(..., min_length=2, max_length=64)
    incident_date: date
    police_station: str = Field(..., min_length=2, max_length=128)
    district: str = Field(..., min_length=2, max_length=128)
    description: str = Field(..., min_length=10, max_length=10000)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("crime_number")
    @classmethod
    def _val_crime_number(cls, v: str) -> str:
        return normalize_crime_number(v)

    @field_validator("incident_date")
    @classmethod
    def _val_incident_date(cls, v: date) -> date:
        if v < MIN_INCIDENT_DATE:
            raise ValueError(f"Incident date cannot precede {MIN_INCIDENT_DATE.isoformat()}.")
        if v > date.today():
            raise ValueError("Incident date cannot be in the future.")
        return v

    @field_validator("police_station", "district")
    @classmethod
    def _val_place(cls, v: str) -> str:
        cleaned = normalize_collapse_spaces(v)
        if len(cleaned) < 2 or len(cleaned) > 128:
            raise ValueError("Field must be between 2 and 128 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _val_description(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 10 or len(cleaned) > 10000:
            raise ValueError("Case description must be between 10 and 10000 characters.")
        return cleaned

    @field_validator("idempotency_key")
    @classmethod
    def _val_idem(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not IDEMPOTENCY_KEY_RE.match(cleaned):
            raise ValueError("Invalid idempotency_key format.")
        return cleaned


class CaseUpdateRequest(BaseModel):
    """Explicit update schema excluding protected fields (ID, creator, timestamps, status)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    expected_version: int = Field(..., ge=1)
    crime_number: str | None = Field(default=None, min_length=2, max_length=64)
    incident_date: date | None = None
    police_station: str | None = Field(default=None, min_length=2, max_length=128)
    district: str | None = Field(default=None, min_length=2, max_length=128)
    description: str | None = Field(default=None, min_length=10, max_length=10000)

    @field_validator("crime_number")
    @classmethod
    def _val_crime_number(cls, v: str | None) -> str | None:
        return normalize_crime_number(v) if v is not None else None

    @field_validator("incident_date")
    @classmethod
    def _val_incident_date(cls, v: date | None) -> date | None:
        if v is None:
            return None
        if v < MIN_INCIDENT_DATE or v > date.today():
            raise ValueError("Incident date is out of valid range.")
        return v

    @field_validator("police_station", "district")
    @classmethod
    def _val_place(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = normalize_collapse_spaces(v)
        if len(cleaned) < 2 or len(cleaned) > 128:
            raise ValueError("Field must be between 2 and 128 characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def _val_description(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if len(cleaned) < 10 or len(cleaned) > 10000:
            raise ValueError("Case description must be between 10 and 10000 characters.")
        return cleaned


class CaseStatusChangeRequest(BaseModel):
    """Status transition request with optimistic concurrency version."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    expected_version: int = Field(..., ge=1)
    new_status: CaseStatus
    reason: str | None = Field(default=None, max_length=500)


class CaseReopenRequest(BaseModel):
    """Explicit request to reopen a CLOSED case with mandatory reason."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    expected_version: int = Field(..., ge=1)
    target_status: Literal[CaseStatus.OPEN, CaseStatus.UNDER_INVESTIGATION] = CaseStatus.OPEN
    reason: str = Field(..., min_length=10, max_length=500)

    @field_validator("reason")
    @classmethod
    def _val_reason(cls, v: str) -> str:
        cleaned = normalize_collapse_spaces(v)
        if len(cleaned) < 10:
            raise ValueError("Reopen reason must be at least 10 characters.")
        return cleaned


class CaseSummaryDTO(BaseModel):
    """Safe case list representation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    crime_number: str
    incident_date: date
    police_station: str
    district: str
    status: CaseStatus
    version: int
    created_at: datetime
    updated_at: datetime
    last_activity_at: datetime
    last_accessed_at: datetime | None


class CaseHistoryEventDTO(BaseModel):
    """Immutable case activity history entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    actor_id: str
    actor_username: str
    event_type: str
    occurred_at: datetime
    summary: str
    changes: dict[str, Any]
    result: str


class CaseDetailDTO(BaseModel):
    """Full authorized case detail representation including creator info & history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    crime_number: str
    incident_date: date
    police_station: str
    district: str
    description: str
    status: CaseStatus
    version: int
    created_by_id: str
    created_by_username: str
    created_by_display_name: str
    assigned_io_id: str
    created_at: datetime
    updated_at: datetime
    last_activity_at: datetime
    last_accessed_at: datetime | None
    history: list[CaseHistoryEventDTO]


class CaseListResponse(BaseModel):
    """Paginated case listing strictly scoped to the requesting IO."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[CaseSummaryDTO]
    total: int
    page: int
    page_size: int
    total_pages: int


class CaseDashboardSummaryDTO(BaseModel):
    """Authorized IO dashboard counts and recently accessed cases."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_cases: int
    open_cases: int
    under_investigation_cases: int
    on_hold_cases: int
    closed_cases: int
    recent_cases: list[CaseSummaryDTO]
