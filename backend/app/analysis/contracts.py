"""Core contracts, neutral finding categories, and typed schemas for investigation analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.parsing.normalization import normalize_phone


class FindingCategory(StrEnum):
    """Neutral classification categories for deterministic investigation findings."""

    OBSERVED_FACT = "OBSERVED_FACT"
    CALCULATED_STATISTIC = "CALCULATED_STATISTIC"
    POTENTIAL_INDICATOR = "POTENTIAL_INDICATOR"
    DATA_INCONSISTENCY = "DATA_INCONSISTENCY"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class AnalysisType(StrEnum):
    """Supported deterministic investigation analysis modules."""

    NUMBER_PROFILE = "NUMBER_PROFILE"
    CONTACT_FREQUENCY = "CONTACT_FREQUENCY"
    TIME_ACTIVITY = "TIME_ACTIVITY"
    IMEI_IMSI = "IMEI_IMSI"
    CELL_TOWERS = "CELL_TOWERS"
    IPDR_ANALYSIS = "IPDR_ANALYSIS"
    BANK_ANALYSIS = "BANK_ANALYSIS"
    CDR_BANK_CORRELATION = "CDR_BANK_CORRELATION"
    IPDR_CASE_CORRELATION = "IPDR_CASE_CORRELATION"
    CROSS_CASE_CORRELATION = "CROSS_CASE_CORRELATION"


ENGINE_VERSION = "1.0.0"

ALGORITHM_VERSIONS: dict[str, str] = {
    AnalysisType.NUMBER_PROFILE.value: "1.0.0",
    AnalysisType.CONTACT_FREQUENCY.value: "1.0.0",
    AnalysisType.TIME_ACTIVITY.value: "1.0.0",
    AnalysisType.IMEI_IMSI.value: "1.0.0",
    AnalysisType.CELL_TOWERS.value: "1.0.0",
    AnalysisType.IPDR_ANALYSIS.value: "1.0.0",
    AnalysisType.BANK_ANALYSIS.value: "1.0.0",
    AnalysisType.CDR_BANK_CORRELATION.value: "1.0.0",
    AnalysisType.IPDR_CASE_CORRELATION.value: "1.0.0",
    AnalysisType.CROSS_CASE_CORRELATION.value: "1.0.0",
}


def as_utc(dt: datetime | None) -> datetime | None:
    """Normalize SQLite naive or aware datetime to UTC consistently."""
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def normalize_phone_identifier(raw: str | None) -> str | None:
    """Normalize phone number via parsing normalization utility without inventing country codes."""
    if not raw or not raw.strip():
        return None
    res = normalize_phone(raw)
    return res.normalized or raw.strip()


@dataclass(frozen=True)
class AnalysisSourceRef:
    """Immutable provenance citation linking an analysis result back to parsed evidence."""

    record_id: str
    record_type: str  # CDR | IPDR | CAF | BANK
    case_id: str
    case_number: str | None
    evidence_file_id: str
    source_filename: str
    source_relative_path: str | None
    row_number: int | None
    page_number: int | None
    source_sha256: str | None
    processing_job_id: str | None
    timestamp_iso: str | None = None
    provenance_verified: bool = True
    unsupported_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize source reference to JSON-safe dictionary."""
        return {
            "record_id": self.record_id,
            "record_type": self.record_type,
            "case_id": self.case_id,
            "case_number": self.case_number,
            "evidence_file_id": self.evidence_file_id,
            "source_filename": self.source_filename,
            "source_relative_path": self.source_relative_path,
            "row_number": self.row_number,
            "page_number": self.page_number,
            "source_sha256": self.source_sha256,
            "processing_job_id": self.processing_job_id,
            "timestamp_iso": self.timestamp_iso,
            "provenance_verified": self.provenance_verified,
            "unsupported_reason": self.unsupported_reason,
        }


@dataclass(frozen=True)
class AnalysisFinding:
    """Neutral, structured, provenance-backed analysis output unit."""

    result_key: str
    finding_category: FindingCategory
    title: str
    description: str
    method_description: str
    parameters: dict[str, Any]
    result_payload: dict[str, Any]
    limitations: str
    data_quality_note: str | None = None
    source_references: list[AnalysisSourceRef] = field(default_factory=list)
    input_record_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AnalysisExecutionOutcome:
    """Complete deterministic output returned by an analysis module before persistence."""

    analysis_type: AnalysisType
    algorithm_version: str
    total_input_records: int
    findings: list[AnalysisFinding]
    warnings: list[str] = field(default_factory=list)
