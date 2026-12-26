"""Approved parser registry mapping (file format, classification) to parsers."""

from __future__ import annotations

from dataclasses import dataclass

from app.parsing.contracts import FormatParseError, FormatRequiresOcrError
from app.parsing.readers import (
    CsvFormatReader,
    PdfTextFormatReader,
    TextFormatReader,
    XlsFormatReader,
    XlsxFormatReader,
)
from app.schemas.evidence import EvidenceCategory, EvidenceClassification


@dataclass(frozen=True)
class SelectedParserBinding:
    """Approved parser & extractor pairing with explicit version traceability."""

    parser_name: str
    parser_version: str
    mode: str  # TABULAR | PDF_TEXT | TEXT
    reader: object


class ParserRegistry:
    """Static allowlist registry for approved deterministic evidence parsers."""

    _TABULAR_CATEGORIES = frozenset(
        {EvidenceCategory.CSV, EvidenceCategory.XLSX, EvidenceCategory.XLS}
    )
    _SUPPORTED_CLASSIFICATIONS = frozenset(
        {
            EvidenceClassification.CDR,
            EvidenceClassification.IPDR,
            EvidenceClassification.CAF,
            EvidenceClassification.BANK,
        }
    )

    def select_parser(
        self,
        *,
        file_category: EvidenceCategory,
        classification: EvidenceClassification,
    ) -> SelectedParserBinding:
        """Select an approved parser or raise explicit OCR/Unsupported error."""
        if file_category == EvidenceCategory.IMAGE:
            raise FormatRequiresOcrError(
                "Image files require OCR and cannot be parsed in this phase."
            )
        if file_category == EvidenceCategory.UNSUPPORTED:
            raise FormatParseError("Unsupported file format has no approved parser.")
        if classification not in self._SUPPORTED_CLASSIFICATIONS:
            raise FormatParseError(
                f"Classification '{classification.value}' is not assigned a structured parser. "
                "Confirm/correct classification to CDR, IPDR, CAF, or BANK first."
            )

        if file_category == EvidenceCategory.CSV:
            return SelectedParserBinding(
                parser_name=f"csv_{classification.value.lower()}_parser",
                parser_version="1.0.0",
                mode="TABULAR",
                reader=CsvFormatReader(),
            )
        if file_category == EvidenceCategory.XLSX:
            return SelectedParserBinding(
                parser_name=f"xlsx_{classification.value.lower()}_parser",
                parser_version="1.0.0",
                mode="TABULAR",
                reader=XlsxFormatReader(),
            )
        if file_category == EvidenceCategory.XLS:
            return SelectedParserBinding(
                parser_name=f"xls_{classification.value.lower()}_parser",
                parser_version="1.0.0",
                mode="TABULAR",
                reader=XlsFormatReader(),
            )
        if file_category == EvidenceCategory.PDF:
            if classification not in {EvidenceClassification.CAF, EvidenceClassification.BANK}:
                raise FormatParseError(
                    "PDF text extraction is only supported for CAF and BANK, "
                    f"not {classification.value}."
                )
            return SelectedParserBinding(
                parser_name=f"pdf_{classification.value.lower()}_parser",
                parser_version="1.0.0",
                mode="PDF_TEXT",
                reader=PdfTextFormatReader(),
            )
        if file_category == EvidenceCategory.TEXT:
            return SelectedParserBinding(
                parser_name=f"text_{classification.value.lower()}_parser",
                parser_version="1.0.0",
                mode="TEXT",
                reader=TextFormatReader(),
            )
        raise FormatParseError(f"No parser registered for {file_category.value}.")
