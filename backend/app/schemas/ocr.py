"""Pydantic request and response schemas for Local Offline OCR."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.evidence import EvidenceCategory, EvidenceClassification, IntegrityStatus

OcrJobStatus = Literal[
    "QUEUED",
    "RUNNING",
    "COMPLETED",
    "COMPLETED_WITH_WARNINGS",
    "FAILED",
    "CANCELLED",
]

OcrPageReviewStatus = Literal["UNREVIEWED", "PENDING_REVIEW", "ACCEPTED", "REJECTED"]
OcrReviewDecision = Literal["ACCEPTED", "REJECTED", "CORRECTED"]


class OcrLanguageOptionDTO(BaseModel):
    """Language pack availability descriptor."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str
    display_name: str
    available: bool
    missing_packs: list[str]
    detail: str


class OcrCapabilitiesResponse(BaseModel):
    """Offline OCR host readiness and language-pack availability."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    engine_name: str
    engine_available: bool
    engine_version: str | None
    license_name: str
    installed_packs: list[str]
    languages: list[OcrLanguageOptionDTO]
    low_confidence_threshold: float
    install_guidance: str | None


class OcrCandidateFileDTO(BaseModel):
    """Inventoried case file eligible for or flagged as needing OCR."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_id: str
    filename: str
    relative_path: str
    detected_category: EvidenceCategory
    classification: EvidenceClassification
    pdf_text_capability: str | None
    integrity_status: IntegrityStatus
    is_selected: bool
    ocr_status_hint: Literal["NEEDS_OCR", "OCR_OPTIONAL", "NOT_APPLICABLE"]
    reason: str
    supported_for_ocr: bool


class OcrPreprocessingRequest(BaseModel):
    """Opt-in preprocessing options applied only to temporary working copies."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    grayscale: bool = True
    auto_contrast: bool = False
    denoise: bool = False
    binarize: bool = False
    rotate_degrees: Literal[0, 90, 180, 270] = 0


class OcrJobStartRequest(BaseModel):
    """Explicit IO-confirmed OCR execution request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_ids: list[str] = Field(..., min_length=1, max_length=100)
    languages: Literal["eng", "tam", "eng+tam", "tam+eng"] = "eng"
    preprocessing: OcrPreprocessingRequest = Field(default_factory=OcrPreprocessingRequest)
    confirm_ocr: bool = Field(...)
    run_async: bool = True


class OcrWarningDTO(BaseModel):
    """Per-job, per-file, or per-page OCR warning."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    evidence_file_id: str
    page_number: int | None
    warning_code: str
    message: str
    created_at: datetime


class OcrJobDTO(BaseModel):
    """Case-scoped OCR job progress and summary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    initiated_by_id: str
    status: OcrJobStatus
    ocr_engine_name: str
    ocr_engine_version: str
    requested_languages: str
    low_confidence_threshold: float
    preprocessing_options: list[str]
    total_files: int
    processed_files: int
    failed_files: int
    total_pages: int
    processed_pages: int
    low_confidence_pages: int
    failed_pages: int
    cancel_requested: bool
    duration_ms: int
    summary_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    warnings: list[OcrWarningDTO] = Field(default_factory=list)


class OcrPageResultDTO(BaseModel):
    """Page-level OCR extract carrying mandatory provenance and 'PROCESSED EXTRACT (OCR)' label."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    job_id: str
    evidence_file_id: str
    source_filename: str
    source_relative_path: str
    source_sha256: str
    page_number: int
    ocr_engine_name: str
    ocr_engine_version: str
    language_config: str
    preprocessing_applied: list[str]
    output_label: str
    extracted_text: str
    confidence_score: float | None
    is_low_confidence: bool
    processing_status: str
    warning_detail: str | None
    error_detail: str | None
    duration_ms: int
    processed_at: datetime
    review_status: OcrPageReviewStatus
    reviewed_by_id: str | None
    reviewed_at: datetime | None
    review_notes: str | None
    latest_reviewed_text: str | None = None
    reviewed_version_count: int = 0


class OcrPageListResponse(BaseModel):
    """Paginated OCR page results."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[OcrPageResultDTO]
    total: int
    page: int
    page_size: int
    total_pages: int


class OcrPageReviewRequest(BaseModel):
    """IO review decision preserving original OCR output and confidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: OcrReviewDecision
    reviewed_text: str | None = Field(default=None, max_length=250_000)
    review_notes: str | None = Field(default=None, max_length=512)


class OcrReviewedVersionDTO(BaseModel):
    """Immutable reviewed/corrected version of an OCR page result."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    ocr_page_result_id: str
    version_number: int
    decision: OcrReviewDecision
    reviewed_text: str
    review_notes: str | None
    original_confidence_score: float | None
    created_by_id: str
    created_at: datetime


class VerifiedOcrExtractDTO(BaseModel):
    """Prompt 6 integration contract exposing verified OCR text (blocks unreviewed low-conf)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ocr_page_result_id: str
    case_id: str
    job_id: str
    evidence_file_id: str
    source_filename: str
    source_relative_path: str
    source_sha256: str
    page_number: int
    output_label: str
    confidence_score: float | None
    is_low_confidence: bool
    review_status: OcrPageReviewStatus
    text_source: Literal["ORIGINAL_OCR", "REVIEWED_VERSION"]
    verified_text: str
    ocr_engine_name: str
    ocr_engine_version: str
    language_config: str
