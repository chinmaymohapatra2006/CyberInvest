"""Validation layer for analysis parameters and neutral provenance-backed findings."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.analysis.contracts import AnalysisFinding, FindingCategory
from app.analysis.provenance import enforce_finding_provenance
from app.exceptions import ValidationAppError

_PROHIBITED_JUDGMENT_TERMS = (
    "guilty",
    "criminal intent",
    "confirmed fraud",
    "perpetrator",
    "convicted",
)


def fmt_decimal(value: Decimal | None) -> str:
    """Format Decimal deterministically to fixed 2-decimal string without float rounding."""
    if value is None:
        return "0.00"
    return f"{value.quantize(Decimal('0.01'))}"


class AnalysisValidator:
    """Validates parameter invariants and output neutrality/provenance before persistence."""

    @staticmethod
    def validate_date_range(date_from: date | None, date_to: date | None) -> None:
        if date_from is not None and date_to is not None and date_from > date_to:
            raise ValidationAppError("date_from must not be later than date_to.")

    @staticmethod
    def validate_required_phone(phone_number: str | None) -> str:
        if not phone_number or not phone_number.strip():
            raise ValidationAppError(
                "A valid target phone number is required for this analysis."
            )
        cleaned = phone_number.strip()
        if len(cleaned) > 32:
            raise ValidationAppError(
                "Phone number exceeds maximum supported length (32 characters)."
            )
        return cleaned

    @staticmethod
    def validate_findings(findings: list[AnalysisFinding]) -> list[AnalysisFinding]:
        """Validate neutrality, category enums, and strict source provenance on every finding."""
        validated: list[AnalysisFinding] = []
        for item in findings:
            # Verify enum validity explicitly.
            category = FindingCategory(item.finding_category)
            lowered_title = item.title.lower()
            for term in _PROHIBITED_JUDGMENT_TERMS:
                if term in lowered_title:
                    raise ValueError(
                        f"Neutrality violation: finding title contains '{term}'."
                    )
            checked = enforce_finding_provenance(
                AnalysisFinding(
                    result_key=item.result_key,
                    finding_category=category,
                    title=item.title,
                    description=item.description,
                    method_description=item.method_description,
                    parameters=item.parameters,
                    result_payload=AnalysisValidator._ensure_json_safe(item.result_payload),
                    limitations=item.limitations,
                    data_quality_note=item.data_quality_note,
                    source_references=item.source_references,
                    input_record_ids=item.input_record_ids,
                )
            )
            validated.append(checked)
        return validated

    @staticmethod
    def _ensure_json_safe(obj: Any) -> Any:
        if isinstance(obj, Decimal):
            return fmt_decimal(obj)
        if isinstance(obj, dict):
            return {k: AnalysisValidator._ensure_json_safe(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [AnalysisValidator._ensure_json_safe(v) for v in obj]
        return obj
