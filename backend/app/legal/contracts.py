"""Core contracts, disclaimers, and authoritative domain boundaries for Legal References."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

LEGAL_DISCLAIMER = (
    "Legal information is provided for reference and investigation support only. "
    "It is not a legal opinion. Verify applicable provisions, amendments and procedural "
    "requirements with the competent Legal Cell or qualified legal professional."
)

LEGAL_CELL_WARNING = (
    "Statutory applicability depends on verified incident dates, factual elements, and "
    "judicial interpretation. Refer this assessment to the competent Legal Cell."
)

PACKAGE_STALENESS_DAYS = 180

BNS_COMMENCEMENT_DATE = date(2024, 7, 1)


@dataclass(frozen=True)
class ApplicabilityResult:
    """Deterministic date, commencement, and transition assessment for a legal provision."""

    can_determine: bool
    applicable_on_incident_date: bool | None
    status_label: str  # APPLICABLE | PRE_COMMENCEMENT | POST_REPEAL | TRANSITIONAL | INDETERMINATE
    requires_legal_cell_review: bool
    explanation: str
    missing_information: list[str]


@dataclass(frozen=True)
class PackageVerificationResult:
    """Result of offline manifest & SHA-256 package integrity inspection."""

    valid: bool
    package_version: str | None
    computed_manifest_sha256: str | None
    errors: list[str]


@dataclass(frozen=True)
class ProvisionSearchResult:
    """Structured search hit anchored to a verified provision version."""

    provision_id: str
    version_id: str
    act_code: str
    act_name: str
    short_name: str
    section_number: str
    heading: str
    topic_tags: list[str]
    statutory_text: str | None
    is_verbatim_text: bool
    summary_text: str
    version_identifier: str
    effective_from: date | None
    effective_to: date | None
    repealed_or_superseded: bool
    amendment_note: str | None
    verification_status: str
    verified_at: datetime
    official_source_name: str
    official_source_url: str
    package_status: str
