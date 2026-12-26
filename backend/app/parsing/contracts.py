"""Common contracts and DTOs for format parsers, category extractors, and provenance."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, BinaryIO, Protocol


class ValidationOutcome(str, Enum):
    """Per-record validation outcome."""

    ACCEPTED = "ACCEPTED"
    ACCEPTED_WITH_WARNINGS = "ACCEPTED_WITH_WARNINGS"
    REJECTED = "REJECTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class FormatParseError(RuntimeError):
    """Raised when a source file violates format safety bounds or cannot be parsed."""


class FormatRequiresOcrError(RuntimeError):
    """Raised when a PDF or image has no extractable text and requires future OCR."""


class ParseCancelledError(RuntimeError):
    """Raised when cooperative cancellation interrupts file parsing."""


@dataclass(frozen=True)
class ProvenanceContext:
    """Immutable source provenance attached to every extracted or rejected record."""

    case_id: str
    evidence_file_id: str
    source_filename: str
    source_relative_path: str
    source_sha256: str
    parser_name: str
    parser_version: str
    job_id: str
    processed_at: datetime


@dataclass(frozen=True)
class TabularRow:
    """Single source row extracted from CSV, XLSX, or XLS (1-based row_number)."""

    row_number: int
    cells: tuple[str, ...]


@dataclass(frozen=True)
class PdfPageText:
    """Single text page extracted from a text-based PDF (1-based page_number)."""

    page_number: int
    text: str


@dataclass(frozen=True)
class TextLineRecord:
    """Single line extracted from a plain text evidence file (1-based line_number)."""

    line_number: int
    text: str


@dataclass(frozen=True)
class ParserLimits:
    """Resource and safety bounds passed to format readers."""

    max_rows: int = 500_000
    max_columns: int = 128
    max_xlsx_uncompressed_bytes: int = 268_435_456
    max_xlsx_compression_ratio: int = 50


class TabularReaderProtocol(Protocol):
    """Interface implemented by streaming CSV, XLSX, and XLS readers."""

    name: str
    version: str

    def iter_rows(
        self,
        stream: BinaryIO,
        *,
        limits: ParserLimits,
        cancel_check: Callable[[], bool] | None = None,
    ) -> Iterator[TabularRow]: ...


@dataclass(frozen=True)
class ExtractedRowPayload:
    """Normalized candidate record emitted by a category extractor before DB persistence."""

    source_row_number: int | None
    source_page_number: int | None
    outcome: ValidationOutcome
    validation_rule: str
    validation_notes: str | None
    normalized_fields: dict[str, Any] = field(default_factory=dict)
    extra_fields: dict[str, Any] = field(default_factory=dict)
    raw_preview: dict[str, Any] = field(default_factory=dict)
