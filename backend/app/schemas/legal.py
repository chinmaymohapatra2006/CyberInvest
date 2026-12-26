"""Pydantic schemas for Controlled Offline Legal References, Packages & Case Advisory."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class LegalSearchResultDTO(BaseModel):
    provision_id: str
    version_id: str
    act_code: str
    act_name: str
    short_name: str
    section_number: str
    heading: str
    topic_tags: list[str]
    statutory_text: str | None = None
    is_verbatim_text: bool
    summary_text: str
    version_identifier: str
    effective_from: date | None = None
    effective_to: date | None = None
    repealed_or_superseded: bool
    amendment_note: str | None = None
    verification_status: str
    verified_at: datetime
    official_source_name: str
    official_source_url: str
    package_status: str


class LegalVersionDTO(BaseModel):
    id: str
    version_identifier: str
    statutory_text: str | None = None
    is_verbatim_text: bool
    summary_text: str
    effective_from: date | None = None
    effective_to: date | None = None
    amendment_note: str | None = None
    verification_status: str
    verified_at: datetime
    official_source_url: str
    is_current: bool


class LegalAmendmentDTO(BaseModel):
    id: str
    amending_act_or_gazette: str
    effective_date: date | None = None
    change_summary: str
    recorded_at: datetime


class LegalApplicabilityDTO(BaseModel):
    can_determine: bool
    applicable_on_incident_date: bool | None = None
    status_label: str
    requires_legal_cell_review: bool
    explanation: str
    missing_information: list[str]


class LegalProvisionDetailResponse(BaseModel):
    provision_id: str
    act_code: str
    act_name: str
    short_name: str
    section_number: str
    heading: str
    topic_tags: list[str]
    repealed_or_superseded: bool
    official_authority_name: str
    selected_version: LegalVersionDTO
    all_versions: list[LegalVersionDTO]
    amendments: list[LegalAmendmentDTO]
    applicability: LegalApplicabilityDTO
    disclaimer: str


class LegalPackageStatusDTO(BaseModel):
    id: str
    package_version: str
    title: str
    created_at_package: datetime
    source_verified_at: datetime
    installed_at: datetime
    manifest_sha256: str
    signature_status: str
    status: str
    is_outdated: bool
    provisions_count: int


class InstallLegalPackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    package_payload: dict[str, Any]


class InstallLegalPackageResponse(BaseModel):
    installed_package: LegalPackageStatusDTO
    provisions_added: int
    new_versions: int
    unchanged_duplicates: int


class CaseLegalAdvisoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_asked: str = Field(min_length=3, max_length=512)
    selected_facts: list[str] = Field(default_factory=list, max_length=15)
    legal_topic: str | None = Field(default=None, max_length=128)
    act_code: str | None = Field(default=None, max_length=64)
    section_number: str | None = Field(default=None, max_length=64)


class CaseLegalReferenceDTO(BaseModel):
    id: str
    case_id: str
    provision_id: str
    provision_version_id: str
    requires_legal_cell_review: bool
    marked_for_review: bool
    review_notes: str | None = None
    created_at: datetime
    advisory: dict[str, Any]


class MarkLegalReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notes: str | None = Field(default=None, max_length=512)
