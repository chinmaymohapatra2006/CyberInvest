"""Core contracts and mandatory disclaimers for Document & Report Generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

REQUIRED_REPORT_DISCLAIMER = (
    "This document is a processed extract. Original files are preserved unaltered."
)

SECONDARY_REPORT_DISCLOSURE = (
    "This report is compiled deterministically from available digital records and system "
    "processing. Observations, statistics, and potential indicators require independent "
    "verification by the Investigating Officer. It is not an independent legal determination "
    "or proof of guilt. Original evidence files must be consulted where necessary."
)


class DocumentType(StrEnum):
    REPORT = "REPORT"
    OFFICIAL_LETTER = "OFFICIAL_LETTER"
    EMAIL_DRAFT = "EMAIL_DRAFT"


class DocumentFormat(StrEnum):
    PDF = "PDF"
    DOCX = "DOCX"
    TXT = "TXT"


class DocumentStatus(StrEnum):
    PREVIEW = "PREVIEW"
    FINALIZED = "FINALIZED"
    FAILED = "FAILED"
    INVALIDATED = "INVALIDATED"


@dataclass(frozen=True)
class DocumentSection:
    """Single deterministic section inside a rendered investigation document."""

    key: str
    heading: str
    classification: str  # OBSERVED_FACT | CALCULATED_STATISTIC | POTENTIAL_INDICATOR | DATA_INCONSISTENCY | RECOMMENDATION | METADATA | LEGAL_REFERENCE  # noqa: E501
    paragraphs: list[str]
    source_citations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "heading": self.heading,
            "classification": self.classification,
            "paragraphs": self.paragraphs,
            "source_citations": self.source_citations,
        }


@dataclass(frozen=True)
class DocumentRenderModel:
    """Complete pre-rendered preview structure stored & converted to PDF, DOCX, or TXT."""

    document_type: str
    language: str
    template_code: str
    template_version: str
    title: str
    header_lines: list[str]
    sections: list[DocumentSection]
    footer_disclaimer: str | None = None
    source_fingerprint_sha256: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document_type": self.document_type,
            "language": self.language,
            "template_code": self.template_code,
            "template_version": self.template_version,
            "title": self.title,
            "header_lines": self.header_lines,
            "sections": [s.to_dict() for s in self.sections],
            "footer_disclaimer": self.footer_disclaimer,
            "source_fingerprint_sha256": self.source_fingerprint_sha256,
            "warnings": self.warnings,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> DocumentRenderModel:
        return cls(
            document_type=str(raw["document_type"]),
            language=str(raw["language"]),
            template_code=str(raw["template_code"]),
            template_version=str(raw["template_version"]),
            title=str(raw["title"]),
            header_lines=list(raw.get("header_lines", [])),
            sections=[
                DocumentSection(
                    key=str(s["key"]),
                    heading=str(s["heading"]),
                    classification=str(s["classification"]),
                    paragraphs=list(s.get("paragraphs", [])),
                    source_citations=list(s.get("source_citations", [])),
                )
                for s in raw.get("sections", [])
            ],
            footer_disclaimer=raw.get("footer_disclaimer"),
            source_fingerprint_sha256=str(raw.get("source_fingerprint_sha256", "")),
            warnings=list(raw.get("warnings", [])),
        )
