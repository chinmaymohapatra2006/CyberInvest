"""Pydantic schemas for deterministic investigation analysis jobs and provenance findings."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AnalysisParametersInput(BaseModel):
    """Typed, bounded configuration parameters for deterministic analysis jobs."""

    model_config = ConfigDict(extra="forbid")

    target_number: str | None = Field(default=None, max_length=32)
    account_reference: str | None = Field(default=None, max_length=128)
    target_identifier: str | None = Field(default=None, max_length=128)
    date_from: date | None = None
    date_to: date | None = None
    top_n: int = Field(default=25, ge=1, le=100)
    ranking_by: Literal["call_count", "duration_seconds"] = "call_count"
    night_start_hour: int = Field(default=22, ge=0, le=23)
    night_end_hour: int = Field(default=5, ge=0, le=23)
    spike_multiplier: float = Field(default=2.0, ge=1.1, le=20.0)
    gap_hours_threshold: int = Field(default=24, ge=1, le=720)
    window_minutes: int = Field(default=30, ge=1, le=1440)
    rapid_window_days: int = Field(default=1, ge=0, le=30)
    round_amount_multiple: Decimal = Field(default=Decimal("1000.00"), ge=Decimal("1.00"))
    burst_min_count: int = Field(default=3, ge=2, le=100)
    volume_spike_multiplier: Decimal = Field(default=Decimal("3.0"), ge=Decimal("1.1"))


class CreateAnalysisJobRequest(BaseModel):
    """Request payload to execute a deterministic investigation analysis job."""

    model_config = ConfigDict(extra="forbid")

    analysis_type: Literal[
        "NUMBER_PROFILE",
        "CONTACT_FREQUENCY",
        "TIME_ACTIVITY",
        "IMEI_IMSI",
        "CELL_TOWERS",
        "IPDR_ANALYSIS",
        "BANK_ANALYSIS",
        "CDR_BANK_CORRELATION",
        "IPDR_CASE_CORRELATION",
        "CROSS_CASE_CORRELATION",
    ]
    parameters: AnalysisParametersInput = Field(default_factory=AnalysisParametersInput)


class CrossCaseCorrelationRequest(BaseModel):
    """Request payload for IO-authorized cross-case common-identifier discovery."""

    model_config = ConfigDict(extra="forbid")

    anchor_case_id: str = Field(min_length=1, max_length=64)
    target_identifier: str | None = Field(default=None, max_length=128)


class AnalysisSourceRefDTO(BaseModel):
    """Verified evidence provenance reference attached to an analysis finding."""

    record_id: str
    record_type: str
    case_id: str
    case_number: str | None = None
    evidence_file_id: str
    source_filename: str
    source_relative_path: str | None = None
    row_number: int | None = None
    page_number: int | None = None
    source_sha256: str | None = None
    processing_job_id: str | None = None
    timestamp_iso: str | None = None
    provenance_verified: bool
    unsupported_reason: str | None = None


class AnalysisFindingDTO(BaseModel):
    """Neutral provenance-backed investigation finding DTO."""

    id: str
    case_id: str
    job_id: str
    analysis_type: str
    result_key: str
    algorithm_version: str
    finding_category: str
    title: str
    description: str
    method_description: str
    parameters: dict[str, Any]
    result_payload: dict[str, Any]
    limitations: str
    data_quality_note: str | None = None
    source_references: list[AnalysisSourceRefDTO]
    input_record_count: int
    executed_by_id: str
    executed_at: datetime


class AnalysisJobDTO(BaseModel):
    """Analysis execution job lifecycle status DTO."""

    id: str
    case_id: str
    initiated_by_id: str
    analysis_type: str
    algorithm_version: str
    status: str
    parameters: dict[str, Any]
    parameters_hash: str
    progress_pct: int
    total_input_records: int
    warnings_count: int
    cancel_requested: bool
    duration_ms: int
    summary_message: str | None = None
    error_detail: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AnalysisJobDetailResponse(BaseModel):
    """Full analysis job header plus all deterministic findings."""

    job: AnalysisJobDTO
    findings: list[AnalysisFindingDTO]
