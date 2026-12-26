"""Temporal commencement, transition, repeal, and jurisdiction safeguards."""

from __future__ import annotations

from datetime import date

from app.database.legal_models import LegalActModel, LegalProvisionVersionModel
from app.legal.contracts import BNS_COMMENCEMENT_DATE, ApplicabilityResult


class ApplicabilityAnalyzer:
    """Evaluates statutory applicability cleanly without guessing missing facts."""

    @staticmethod
    def evaluate(
        *,
        act: LegalActModel,
        version: LegalProvisionVersionModel,
        incident_date: date | None,
        jurisdiction: str | None = "INDIA",
    ) -> ApplicabilityResult:
        missing: list[str] = []
        if not jurisdiction or not jurisdiction.strip():
            missing.append("Jurisdiction was not supplied.")
            return ApplicabilityResult(
                can_determine=False,
                applicable_on_incident_date=None,
                status_label="INDETERMINATE",
                requires_legal_cell_review=True,
                explanation="Jurisdiction cannot be determined without verified territorial locus.",
                missing_information=missing,
            )

        if incident_date is None:
            missing.append("Incident date was not supplied or verified.")
            return ApplicabilityResult(
                can_determine=False,
                applicable_on_incident_date=None,
                status_label="INDETERMINATE",
                requires_legal_cell_review=True,
                explanation=(
                    f"Applicability of {act.short_name} ({version.version_identifier}) cannot be "
                    "determined reliably without a verified incident date (e.g., BNS/BNSS/BSA "
                    "commenced 2024-07-01 replacing IPC/CrPC/IEA)."
                ),
                missing_information=missing,
            )

        # Check pre-commencement / transition boundary
        eff_from = version.effective_from or act.commencement_date
        eff_to = version.effective_to or act.repealed_date

        if eff_from is not None and incident_date < eff_from:
            return ApplicabilityResult(
                can_determine=True,
                applicable_on_incident_date=False,
                status_label="PRE_COMMENCEMENT",
                requires_legal_cell_review=True,
                explanation=(
                    f"Incident date {incident_date.isoformat()} precedes effective date "
                    f"{eff_from.isoformat()} of {act.short_name} version {version.version_identifier}. "  # noqa: E501
                    "Verify legacy statute applicability and transitional savings with Legal Cell."
                ),
                missing_information=[],
            )

        if eff_to is not None and incident_date > eff_to:
            return ApplicabilityResult(
                can_determine=True,
                applicable_on_incident_date=False,
                status_label="POST_REPEAL",
                requires_legal_cell_review=True,
                explanation=(
                    f"Incident date {incident_date.isoformat()} falls after repeal/expiry date "
                    f"{eff_to.isoformat()} of {act.short_name}. Refer to successor enactment "
                    "or transitional provisions via Legal Cell."
                ),
                missing_information=[],
            )

        transitional_flag = False
        notes = [
            f"Provision version {version.version_identifier} covers incident date "
            f"{incident_date.isoformat()} within verified dates."
        ]
        if act.status == "PARTIALLY_COMMENCED":
            transitional_flag = True
            notes.append(
                f"{act.short_name} has staggered/partial section commencement dates; verify Gazette notification for this specific sub-section."  # noqa: E501
            )
        if act.repeals_act_code and incident_date >= BNS_COMMENCEMENT_DATE:
            transitional_flag = True
            notes.append(
                f"Replaced legacy code ({act.repeals_act_code}) effective 2024-07-01; confirm savings clause if proceedings began earlier."  # noqa: E501
            )

        return ApplicabilityResult(
            can_determine=True,
            applicable_on_incident_date=True,
            status_label="TRANSITIONAL" if transitional_flag else "APPLICABLE",
            requires_legal_cell_review=True,  # Human Legal Cell verification always advised
            explanation=" ".join(notes),
            missing_information=[],
        )
