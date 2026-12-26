"""Conservative evidence classification suggestion & IO confirmation/correction.

Purpose:
    Suggests initial categories (CDR, IPDR, CAF, BANK, OTHER) strictly from
    explicit filename/path indicators without inspecting or claiming understanding
    of file contents, and tracks IO confirmations/corrections with audit events.
"""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.database.evidence_models import EvidenceFileModel
from app.exceptions import NotFoundAppError, ValidationAppError
from app.schemas.evidence import (
    ClassificationSource,
    EvidenceCategory,
    EvidenceClassification,
)
from app.security import ActorContext, AuthorizationService, Permission

_COMPATIBLE_CATEGORIES = frozenset(
    {
        EvidenceCategory.CSV,
        EvidenceCategory.XLSX,
        EvidenceCategory.XLS,
        EvidenceCategory.PDF,
        EvidenceCategory.TEXT,
    }
)

_PATTERNS: tuple[tuple[re.Pattern[str], EvidenceClassification], ...] = (
    (re.compile(r"(^|[^a-z0-9])(cdr|call[_-]?detail)([^a-z0-9]|$)"), EvidenceClassification.CDR),
    (re.compile(r"(^|[^a-z0-9])(ipdr|ip[_-]?detail)([^a-z0-9]|$)"), EvidenceClassification.IPDR),
    (
        re.compile(r"(^|[^a-z0-9])(caf|customer[_-]?application)([^a-z0-9]|$)"),
        EvidenceClassification.CAF,
    ),
    (
        re.compile(r"(^|[^a-z0-9])(bank[_-]?stmt|bank[_-]?statement|acct[_-]?stmt|passbook)([^a-z0-9]|$)"),
        EvidenceClassification.BANK,
    ),
)


def suggest_classification(
    *, relative_path: str, detected_category: EvidenceCategory
) -> tuple[EvidenceClassification, ClassificationSource]:
    """Conservatively suggest a category only when unambiguous filename cues match."""
    if detected_category not in _COMPATIBLE_CATEGORIES:
        return EvidenceClassification.OTHER, ClassificationSource.SYSTEM_SUGGESTION

    lowered = relative_path.lower()
    for pattern, classification in _PATTERNS:
        if pattern.search(lowered):
            return classification, ClassificationSource.SYSTEM_SUGGESTION
    return EvidenceClassification.OTHER, ClassificationSource.SYSTEM_SUGGESTION


class FileClassificationService:
    """Allows authorized IOs to confirm or correct evidence file classifications."""

    def __init__(
        self,
        *,
        case_authz: CaseAuthorizationService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)

    def update_classification(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        file_id: str,
        classification: EvidenceClassification,
        action: str,
    ) -> EvidenceFileModel:
        """Confirm or correct classification on a case-scoped evidence file."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        ev_file = (
            session.query(EvidenceFileModel)
            .filter(
                EvidenceFileModel.id == file_id,
                EvidenceFileModel.case_id == case_row.id,
            )
            .one_or_none()
        )
        if ev_file is None:
            raise NotFoundAppError(
                error_code="EVIDENCE_FILE_NOT_FOUND",
                message="Authorized evidence file was not found.",
            )

        if action not in {"CONFIRM", "CORRECT"}:
            raise ValidationAppError("Invalid classification action.")

        previous = ev_file.classification
        source = (
            ClassificationSource.IO_CONFIRMED
            if action == "CONFIRM"
            else ClassificationSource.IO_CORRECTED
        )
        ev_file.classification = classification.value
        ev_file.classification_source = source.value
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_CLASSIFICATION_UPDATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "evidence_file_id": ev_file.id,
                    "previous_classification": previous,
                    "new_classification": classification.value,
                    "source": source.value,
                },
            ),
        )
        return ev_file
