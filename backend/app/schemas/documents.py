"""Pydantic schemas for Controlled Document Templates, Previews & Finalized Exports."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DocumentTemplateDTO(BaseModel):
    id: str
    template_code: str
    document_type: Literal["REPORT", "OFFICIAL_LETTER", "EMAIL_DRAFT"]
    language: Literal["en", "ta"]
    version: str
    name: str
    description: str
    required_fields: list[str]
    allowed_formats: list[str]


class CreateDocumentPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: Literal["REPORT", "OFFICIAL_LETTER", "EMAIL_DRAFT"]
    output_format: Literal["PDF", "DOCX", "TXT"]
    template_code: str = Field(min_length=3, max_length=64)
    fields: dict[str, str] = Field(default_factory=dict)
    selected_analysis_job_ids: list[str] = Field(default_factory=list, max_length=25)
    selected_legal_reference_ids: list[str] = Field(default_factory=list, max_length=25)
    selected_evidence_file_ids: list[str] = Field(default_factory=list, max_length=50)
    sensitive_identifiers_confirmed: bool = False
    include_confidential_case_details: bool = False


class FinalizeDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_finalization: bool = False


class DocumentEventDTO(BaseModel):
    id: str
    actor_id: str
    event_type: str
    detail: str | None = None
    occurred_at: datetime


class GeneratedDocumentDTO(BaseModel):
    id: str
    case_id: str
    document_type: str
    format: str
    language: str
    version_number: int
    parent_document_id: str | None = None
    is_superseded: bool
    status: str
    template_code: str
    template_version: str
    title: str
    output_filename: str
    file_sha256: str | None = None
    file_size_bytes: int
    source_fingerprint_sha256: str
    rendered_preview: dict[str, Any]
    sensitive_identifiers_confirmed: bool
    created_by_id: str
    finalized_by_id: str | None = None
    created_at: datetime
    finalized_at: datetime | None = None
    error_detail: str | None = None


class GeneratedDocumentDetailResponse(BaseModel):
    document: GeneratedDocumentDTO
    events: list[DocumentEventDTO]
