"""Evidence Parsing, Column Mapping, Normalization, Validation & Provenance subsystem."""

from app.parsing.contracts import (
    ExtractedRowPayload,
    FormatParseError,
    FormatRequiresOcrError,
    ParseCancelledError,
    ParserLimits,
    PdfPageText,
    ProvenanceContext,
    TabularRow,
    TextLineRecord,
    ValidationOutcome,
)
from app.parsing.job_manager import ProcessingJobManager
from app.parsing.registry import ParserRegistry
from app.parsing.repository import ParsedRecordRepository

__all__ = [
    "ExtractedRowPayload",
    "FormatParseError",
    "FormatRequiresOcrError",
    "ParseCancelledError",
    "ParsedRecordRepository",
    "ParserLimits",
    "ParserRegistry",
    "PdfPageText",
    "ProcessingJobManager",
    "ProvenanceContext",
    "TabularRow",
    "TextLineRecord",
    "ValidationOutcome",
]
