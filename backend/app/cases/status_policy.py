"""Independent, pure-Python case status-transition and reopening policy.

Purpose:
    Enforces valid case lifecycle transitions without database or HTTP coupling
    so rules can be tested independently and cannot be bypassed by UI callers.
"""

from __future__ import annotations

from app.exceptions import ConflictAppError, ValidationAppError
from app.schemas.cases import CaseStatus

ALLOWED_STATUS_TRANSITIONS: dict[CaseStatus, frozenset[CaseStatus]] = {
    CaseStatus.OPEN: frozenset(
        {
            CaseStatus.UNDER_INVESTIGATION,
            CaseStatus.ON_HOLD,
            CaseStatus.CLOSED,
        }
    ),
    CaseStatus.UNDER_INVESTIGATION: frozenset(
        {
            CaseStatus.OPEN,
            CaseStatus.ON_HOLD,
            CaseStatus.CLOSED,
        }
    ),
    CaseStatus.ON_HOLD: frozenset(
        {
            CaseStatus.OPEN,
            CaseStatus.UNDER_INVESTIGATION,
            CaseStatus.CLOSED,
        }
    ),
    # Closed cases CANNOT transition via ordinary status change; explicit reopen required.
    CaseStatus.CLOSED: frozenset(),
}


def validate_status_transition(
    current_status: CaseStatus,
    target_status: CaseStatus,
) -> CaseStatus:
    """Validate an ordinary status transition; reject closed-case or invalid moves."""
    if current_status == target_status:
        raise ValidationAppError(
            f"Case is already in '{current_status.value}' status."
        )
    if current_status == CaseStatus.CLOSED:
        raise ConflictAppError(
            error_code="CASE_CLOSED_REOPEN_REQUIRED",
            message="Closed cases cannot change status directly; use the explicit reopen action.",
        )
    allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, frozenset())
    if target_status not in allowed:
        raise ConflictAppError(
            error_code="INVALID_STATUS_TRANSITION",
            message=(
                f"Transition from '{current_status.value}' to '{target_status.value}' "
                "is not permitted."
            ),
        )
    return target_status


def validate_editable(current_status: CaseStatus) -> None:
    """Prevent silent edits to closed cases unless explicitly reopened first."""
    if current_status == CaseStatus.CLOSED:
        raise ConflictAppError(
            error_code="CASE_CLOSED_READ_ONLY",
            message="Closed cases cannot be modified until explicitly reopened.",
        )


def validate_reopen(
    current_status: CaseStatus,
    target_status: CaseStatus,
    reason: str,
) -> CaseStatus:
    """Validate explicit reopening of a CLOSED case with mandatory reason."""
    if current_status != CaseStatus.CLOSED:
        raise ConflictAppError(
            error_code="CASE_NOT_CLOSED",
            message="Only CLOSED cases can be reopened.",
        )
    if target_status not in {CaseStatus.OPEN, CaseStatus.UNDER_INVESTIGATION}:
        raise ValidationAppError(
            "Reopened case must transition to OPEN or UNDER_INVESTIGATION."
        )
    if len(reason.strip()) < 10:
        raise ValidationAppError("A reopen reason of at least 10 characters is required.")
    return target_status
