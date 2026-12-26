"""Independent unit tests for pure case status-transition and reopening policy."""

from __future__ import annotations

import pytest

from app.cases.status_policy import (
    validate_editable,
    validate_reopen,
    validate_status_transition,
)
from app.exceptions import ConflictAppError, ValidationAppError
from app.schemas.cases import CaseStatus


def test_valid_case_status_transitions() -> None:
    assert (
        validate_status_transition(CaseStatus.OPEN, CaseStatus.UNDER_INVESTIGATION)
        == CaseStatus.UNDER_INVESTIGATION
    )
    assert (
        validate_status_transition(CaseStatus.UNDER_INVESTIGATION, CaseStatus.ON_HOLD)
        == CaseStatus.ON_HOLD
    )
    assert (
        validate_status_transition(CaseStatus.ON_HOLD, CaseStatus.CLOSED)
        == CaseStatus.CLOSED
    )


def test_closed_case_blocks_direct_edit_and_status_change() -> None:
    with pytest.raises(ConflictAppError, match="reopened"):
        validate_editable(CaseStatus.CLOSED)

    with pytest.raises(ConflictAppError, match="reopen"):
        validate_status_transition(CaseStatus.CLOSED, CaseStatus.OPEN)


def test_reopen_requires_closed_status_and_reason() -> None:
    assert (
        validate_reopen(
            CaseStatus.CLOSED,
            CaseStatus.UNDER_INVESTIGATION,
            "New bank transaction evidence received.",
        )
        == CaseStatus.UNDER_INVESTIGATION
    )

    with pytest.raises(ConflictAppError):
        validate_reopen(
            CaseStatus.OPEN,
            CaseStatus.UNDER_INVESTIGATION,
            "Valid length reason here.",
        )

    with pytest.raises(ValidationAppError):
        validate_reopen(CaseStatus.CLOSED, CaseStatus.OPEN, "short")
