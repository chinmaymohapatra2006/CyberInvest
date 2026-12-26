"""Pydantic DTOs for Explainable Investigation Guidance, Gaps, Data Quality & Questions."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.analysis import AnalysisSourceRefDTO


class CaseCompletenessDTO(BaseModel):
    """Case-data completeness overview (no artificial universal percentage)."""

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


class EvidenceGapDTO(BaseModel):
    """Detected evidence gap record with provenance and verification steps."""

    id: str
    case_id: str
    gap_code: str
    rule_id: str
    rule_version: str
    title: str
    description: str
    detection_reason: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    recommended_action: str
    limitations: str
    source_references: list[AnalysisSourceRefDTO]
    detected_at: datetime


class DataQualityIssueDTO(BaseModel):
    """Detected contradiction or data-quality warning preserving both conflicting sources."""

    id: str
    case_id: str
    issue_key: str
    issue_type: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    title: str
    description: str
    conflicting_sources: list[dict[str, Any]]
    limitations: str
    is_reviewed: bool
    reviewed_by_id: str | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    detected_at: datetime


class RecommendationHistoryDTO(BaseModel):
    """Immutable audit trail entry for recommendation lifecycle changes."""

    id: str
    recommendation_id: str
    actor_id: str
    event_kind: str
    previous_status: str | None = None
    new_status: str | None = None
    previous_priority: str | None = None
    new_priority: str | None = None
    explanation: str | None = None
    created_at: datetime


class GuidanceRecommendationDTO(BaseModel):
    """Explainable investigation guidance recommendation."""

    id: str
    case_id: str
    recommendation_key: str
    rule_id: str
    rule_version: str
    title: str
    description: str
    triggering_observation: str
    reason: str
    source_references: list[AnalysisSourceRefDTO]
    suggested_steps: list[str]
    priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    priority_reason: str
    limitations: str
    status: Literal["NEW", "REVIEWED", "ACCEPTED", "DISMISSED", "COMPLETED"]
    created_at: datetime
    updated_at: datetime


class RecommendationDetailResponse(BaseModel):
    """Full recommendation metadata plus immutable history ledger."""

    recommendation: GuidanceRecommendationDTO
    history: list[RecommendationHistoryDTO]


class GuidanceOverviewResponse(BaseModel):
    """Unified IO guidance dashboard response."""

    completeness: CaseCompletenessDTO
    gaps: list[EvidenceGapDTO]
    data_quality_issues: list[DataQualityIssueDTO]
    recommendations: list[GuidanceRecommendationDTO]


class RunGuidanceAssessmentRequest(BaseModel):
    """Optional question focus when running a deterministic guidance assessment."""

    model_config = ConfigDict(extra="forbid")

    focus_question: Literal[
        "MISSING_INFORMATION",
        "RECORDS_NEEDING_REVIEW",
        "NEXT_VERIFICATION_STEPS",
        "RECORD_INCONSISTENCIES",
        "UNPROCESSED_FILES",
        "UNVERIFIED_OBSERVATIONS",
    ] | None = None


class UpdateRecommendationStatusRequest(BaseModel):
    """IO recommendation status decision payload."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["REVIEWED", "ACCEPTED", "DISMISSED", "COMPLETED"]
    explanation: str | None = Field(default=None, max_length=512)


class UpdateRecommendationPriorityRequest(BaseModel):
    """IO manual priority override requiring an explicit explanation."""

    model_config = ConfigDict(extra="forbid")

    priority: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]
    explanation: str = Field(min_length=3, max_length=512)


class ReviewInconsistencyRequest(BaseModel):
    """IO verification decision on a detected contradiction or data-quality warning."""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["VERIFIED", "ACKNOWLEDGED", "ESCALATED_FOR_FOLLOWUP"] = "VERIFIED"
    notes: str | None = Field(default=None, max_length=512)


class AskGuidanceQuestionRequest(BaseModel):
    """Structured deterministic question or raw query text check."""

    model_config = ConfigDict(extra="forbid")

    question_type: Literal[
        "MISSING_INFORMATION",
        "RECORDS_NEEDING_REVIEW",
        "NEXT_VERIFICATION_STEPS",
        "RECORD_INCONSISTENCIES",
        "UNPROCESSED_FILES",
        "UNVERIFIED_OBSERVATIONS",
    ] | None = None
    question_text: str | None = Field(default=None, max_length=500)


class GuidanceQuestionResponse(BaseModel):
    """Deterministic question response (or honest UNSUPPORTED rejection)."""

    supported: bool
    question_key: str | None = None
    headline: str
    answer_points: list[str]
    related_items: list[dict[str, Any]]
    limitations: str
