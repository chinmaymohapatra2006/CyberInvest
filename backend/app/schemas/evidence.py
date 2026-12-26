"""Pydantic request and response schemas for Evidence Intake, Inventory & Integrity."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvidenceCategory(str, Enum):
    CSV = "CSV"
    XLSX = "XLSX"
    XLS = "XLS"
    PDF = "PDF"
    IMAGE = "IMAGE"
    TEXT = "TEXT"
    UNSUPPORTED = "UNSUPPORTED"


class SignatureStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    UNKNOWN = "UNKNOWN"


class IntegrityStatus(str, Enum):
    MATCH = "MATCH"
    CHANGED = "CHANGED"
    MISSING = "MISSING"
    UNREADABLE = "UNREADABLE"
    VERIFICATION_ERROR = "VERIFICATION_ERROR"
    NOT_HASHED = "NOT_HASHED"


class InventoryStatus(str, Enum):
    INVENTORIED = "INVENTORIED"
    WARNING = "WARNING"
    ERROR = "ERROR"
    MISSING = "MISSING"


class EvidenceClassification(str, Enum):
    CDR = "CDR"
    IPDR = "IPDR"
    CAF = "CAF"
    BANK = "BANK"
    OTHER = "OTHER"


class ClassificationSource(str, Enum):
    SYSTEM_SUGGESTION = "SYSTEM_SUGGESTION"
    IO_CONFIRMED = "IO_CONFIRMED"
    IO_CORRECTED = "IO_CORRECTED"


class ScanTaskStatus(str, Enum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_WARNINGS = "COMPLETED_WITH_WARNINGS"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class FolderAssignRequest(BaseModel):
    """Explicit manual evidence folder assignment request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    folder_path: str = Field(..., min_length=1, max_length=1024)
    confirm_assignment: bool = Field(...)

    @field_validator("folder_path")
    @classmethod
    def _strip_path(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Folder path cannot be empty.")
        return cleaned


class FolderReassignRequest(BaseModel):
    """Explicit reassignment request requiring confirmation and reason."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    folder_path: str = Field(..., min_length=1, max_length=1024)
    confirm_reassignment: bool = Field(...)
    reason: str = Field(..., min_length=10, max_length=512)

    @field_validator("folder_path")
    @classmethod
    def _strip_path(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Folder path cannot be empty.")
        return cleaned

    @field_validator("reason")
    @classmethod
    def _strip_reason(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 10:
            raise ValueError("Reassignment reason must be at least 10 characters.")
        return cleaned


class FolderAssignmentDTO(BaseModel):
    """Safe folder assignment view (omits raw absolute server paths)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    folder_name: str
    assigned_by_id: str
    assigned_by_username: str
    assigned_at: datetime
    assignment_status: Literal["ACTIVE", "SUPERSEDED"]
    previous_assignment_id: str | None
    reassignment_reason: str | None
    superseded_at: datetime | None


class FolderStateResponse(BaseModel):
    """Current active folder assignment + historical reassignments for a case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    active_assignment: FolderAssignmentDTO | None
    history: list[FolderAssignmentDTO]


class ScanStartRequest(BaseModel):
    """Optional scan start options."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_async: bool = True


class ScanTaskDTO(BaseModel):
    """Scan task state and progress summary."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    folder_assignment_id: str
    initiated_by_id: str
    status: ScanTaskStatus
    total_discovered: int
    processed_count: int
    warning_count: int
    error_count: int
    total_bytes_hashed: int
    cancel_requested: bool
    summary_message: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None


class EvidenceFileDTO(BaseModel):
    """Safe inventoried evidence file representation (relative path only)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    case_id: str
    folder_assignment_id: str
    relative_path: str
    filename: str
    file_extension: str
    detected_category: EvidenceCategory
    signature_status: SignatureStatus
    pdf_text_capability: str | None
    size_bytes: int
    file_modified_at: datetime | None
    initial_scan_at: datetime
    baseline_sha256: str | None
    latest_sha256: str | None
    integrity_status: IntegrityStatus
    inventory_status: InventoryStatus
    warning_detail: str | None
    classification: EvidenceClassification
    classification_source: ClassificationSource
    requires_change_acknowledgement: bool
    is_selected: bool


class HashObservationDTO(BaseModel):
    """Immutable SHA-256 baseline or reverification observation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    evidence_file_id: str
    case_id: str
    scan_task_id: str | None
    algorithm: str
    hash_value: str | None
    file_size_bytes: int | None
    duration_ms: int
    observed_at: datetime
    observed_by_id: str
    observation_kind: Literal["INITIAL_BASELINE", "RESCAN", "REVERIFY"]
    verification_result: IntegrityStatus
    detail: str | None


class EvidenceFileDetailDTO(BaseModel):
    """Evidence file metadata paired with complete hash observation history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    file: EvidenceFileDTO
    observations: list[HashObservationDTO]


class EvidenceListResponse(BaseModel):
    """Paginated evidence inventory scoped strictly to an authorized case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[EvidenceFileDTO]
    total: int
    page: int
    page_size: int
    total_pages: int
    selected_count: int
    changed_count: int


class ClassificationUpdateRequest(BaseModel):
    """IO confirmation or correction of file classification."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    classification: EvidenceClassification
    action: Literal["CONFIRM", "CORRECT"]


class AcknowledgeChangeRequest(BaseModel):
    """Explicit authorized decision acknowledging a detected hash/content change."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    reason: str = Field(..., min_length=10, max_length=512)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 10:
            raise ValueError("Acknowledgement reason must be at least 10 characters.")
        return cleaned


class EvidenceSelectionRequest(BaseModel):
    """Batch select or deselect inventoried files within an authorized case."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_ids: list[str] = Field(..., min_length=1, max_length=200)
    selected: bool


class EvidenceSelectionResponse(BaseModel):
    """Result of selection operation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    updated_count: int
    selected: bool
