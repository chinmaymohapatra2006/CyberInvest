"""Pydantic request and response schemas for Evidence Parsing & Processing Jobs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.parsing.contracts import ValidationOutcome
from app.schemas.evidence import EvidenceClassification


class MappingPreviewResponse(BaseModel):
    """Header detection and column-mapping suggestion for IO review."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_id: str
    case_id: str
    classification: EvidenceClassification
    header_row_index: int
    detected_headers: list[str]
    suggested_mappings: dict[str, str]
    confidence: dict[str, str]
    reasons: dict[str, str]
    ambiguous_fields: list[str]
    saved_mapping_id: str | None
    saved_mapping_version: int | None
    saved_mappings: dict[str, str] | None


class ColumnMappingSaveRequest(BaseModel):
    """IO-confirmed or corrected column mapping payload."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    header_row_index: int = Field(..., ge=1, le=50)
    mappings: dict[str, str] = Field(...)


class ColumnMappingDTO(BaseModel):
    """Persisted column mapping summary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    evidence_file_id: str
    category: EvidenceClassification
    mapping_version: int
    header_row_index: int
    detected_headers: list[str]
    mappings: dict[str, str]
    ambiguous_fields: list[str]
    is_confirmed: bool
    confirmed_at: datetime | None


class ProcessingStartRequest(BaseModel):
    """Explicit processing confirmation request for selected files."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_ids: list[str] = Field(..., min_length=1, max_length=100)
    confirm_processing: bool = Field(...)
    run_async: bool = True


class ProcessingFileSummaryDTO(BaseModel):
    """Per-file parsing outcome inside a processing job."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    evidence_file_id: str
    parser_name: str
    parser_version: str
    mapping_id: str | None
    mapping_version: int | None
    status: str
    integrity_verified_sha256: str | None
    rows_read: int
    accepted_count: int
    warning_count: int
    rejected_count: int
    needs_review_count: int
    duration_ms: int
    message: str | None


class ProcessingWarningDTO(BaseModel):
    """Warning emitted during file parsing."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    evidence_file_id: str
    source_row_number: int | None
    source_page_number: int | None
    warning_code: str
    message: str
    created_at: datetime


class ProcessingJobDTO(BaseModel):
    """Processing job status and aggregate summary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    initiated_by_id: str
    status: Literal[
        "QUEUED",
        "RUNNING",
        "COMPLETED",
        "COMPLETED_WITH_WARNINGS",
        "FAILED",
        "CANCELLED",
    ]
    total_files: int
    processed_files: int
    failed_files: int
    total_rows_read: int
    accepted_rows: int
    accepted_with_warnings_rows: int
    rejected_rows: int
    needs_review_rows: int
    cancel_requested: bool
    duration_ms: int
    summary_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    file_summaries: list[ProcessingFileSummaryDTO] = Field(default_factory=list)
    warnings: list[ProcessingWarningDTO] = Field(default_factory=list)


class ParsedRecordDTO(BaseModel):
    """Unified parsed record review item preserving full source provenance."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    job_id: str
    evidence_file_id: str
    category: EvidenceClassification
    source_filename: str
    source_relative_path: str
    source_row_number: int | None
    source_page_number: int | None
    parser_name: str
    parser_version: str
    source_sha256: str
    processed_at: datetime
    validation_outcome: ValidationOutcome
    validation_notes: str | None
    fields: dict[str, Any]
    extra_fields: dict[str, Any]


class ParsedRecordListResponse(BaseModel):
    """Paginated parsed record review response."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[ParsedRecordDTO]
    total: int
    page: int
    page_size: int
    total_pages: int


class RejectedRecordDTO(BaseModel):
    """Rejected or NEEDS_REVIEW record with rule and reason."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    job_id: str
    evidence_file_id: str
    source_filename: str
    source_relative_path: str
    source_row_number: int | None
    source_page_number: int | None
    parser_name: str
    parser_version: str
    source_sha256: str
    processed_at: datetime
    outcome: str
    validation_rule: str
    reason: str
    raw_preview: dict[str, Any]


class RejectedRecordListResponse(BaseModel):
    """Paginated rejected records response."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[RejectedRecordDTO]
    total: int
    page: int
    page_size: int
    total_pages: int
