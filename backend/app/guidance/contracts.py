"""Core contracts, neutral wording guardrails, and typed items for Investigation Guidance."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from app.analysis.contracts import AnalysisSourceRef

_PROHIBITED_ACCUSATORY_PHRASES = (
    "is guilty",
    "proves criminal",
    "definitely responsible",
    "confirmed perpetrator",
    "criminal guilt",
    "suspect risk score",
    "high criminal risk",
    "is a fraudster",
)


class RecommendationStatus(StrEnum):
    """IO review lifecycle statuses for investigation guidance recommendations."""

    NEW = "NEW"
    REVIEWED = "REVIEWED"
    ACCEPTED = "ACCEPTED"
    DISMISSED = "DISMISSED"
    COMPLETED = "COMPLETED"


class GuidancePriority(StrEnum):
    """Transparent, non-punitive verification priority levels."""

    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class GuidanceQuestionType(StrEnum):
    """Supported deterministic investigation questions."""

    MISSING_INFORMATION = "MISSING_INFORMATION"
    RECORDS_NEEDING_REVIEW = "RECORDS_NEEDING_REVIEW"
    NEXT_VERIFICATION_STEPS = "NEXT_VERIFICATION_STEPS"
    RECORD_INCONSISTENCIES = "RECORD_INCONSISTENCIES"
    UNPROCESSED_FILES = "UNPROCESSED_FILES"
    UNVERIFIED_OBSERVATIONS = "UNVERIFIED_OBSERVATIONS"


def check_neutral_wording(*texts: str) -> None:
    """Reject judgmental, accusatory, or guilt-assuming phrases before persistence."""
    for text in texts:
        lowered = text.lower()
        for phrase in _PROHIBITED_ACCUSATORY_PHRASES:
            if phrase in lowered:
                raise ValueError(
                    f"Guidance neutrality violation: forbidden phrase '{phrase}' detected."
                )


def refs_to_dicts(refs: list[AnalysisSourceRef]) -> list[dict[str, Any]]:
    """Serialize deduplicated AnalysisSourceRef objects cleanly."""
    return [r.to_dict() for r in refs]


@dataclass(frozen=True)
class CaseCompletenessReport:
    """Transparent summary of observed evidence categories without universal percentages."""

    case_id: str
    available_categories: list[str]
    missing_categories: list[str]
    total_inventoried_files: int
    unprocessed_files_count: int
    files_needing_ocr_count: int
    integrity_warnings_count: int
    cdr_count: int
    ipdr_count: int
    caf_count: int
    bank_count: int
    rejected_records_count: int
    unconfirmed_mappings_count: int
    ocr_total_pages: int
    ocr_low_confidence_pages: int
    ocr_unreviewed_pages: int
    completed_analysis_jobs: int
    data_quality_warnings: list[str]
    assessment_criteria: list[str]
    limitations: str


@dataclass(frozen=True)
class EvidenceGapItem:
    """Deterministic detected evidence gap with verification steps and provenance."""

    gap_code: str
    rule_id: str
    rule_version: str
    title: str
    description: str
    detection_reason: str
    severity: GuidancePriority
    recommended_action: str
    limitations: str
    source_references: list[AnalysisSourceRef] = field(default_factory=list)


@dataclass(frozen=True)
class DataQualityItem:
    """Detected data-quality issue or contradiction preserving conflicting sources."""

    issue_key: str
    issue_type: str
    severity: GuidancePriority
    title: str
    description: str
    conflicting_sources: list[dict[str, Any]]
    limitations: str


@dataclass(frozen=True)
class GuidanceRecommendationItem:
    """Validated, prioritized, provenance-backed verification recommendation."""

    recommendation_key: str
    rule_id: str
    rule_version: str
    title: str
    description: str
    triggering_observation: str
    reason: str
    source_references: list[AnalysisSourceRef]
    suggested_steps: list[str]
    priority: GuidancePriority
    priority_reason: str
    limitations: str
    priority_criteria_tags: tuple[str, ...] = ()
