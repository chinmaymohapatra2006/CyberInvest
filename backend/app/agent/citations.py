"""Evidence citation builder and provenance verification service.

Never fabricates missing citations; explicitly flags unverified OCR extracts
and marks records missing SHA-256 or file references as unsupported.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class EvidenceCitation(BaseModel):
    """Immutable provenance citation linking an agent finding back to original evidence."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    citation_id: str
    case_number: str
    evidence_filename: str
    evidence_file_id: str
    relative_path: str | None = None
    row_number: int | None = None
    page_number: int | None = None
    processing_job_id: str | None = None
    source_sha256: str | None = None
    is_ocr: bool = False
    ocr_output_label: str | None = None
    ocr_confidence_score: float | None = None
    ocr_review_status: str | None = None
    provenance_verified: bool = True
    unsupported_reason: str | None = None


class EvidenceCitationService:
    """Validates and normalizes evidence provenance citations cleanly."""

    @staticmethod
    def build_citation(
        *,
        citation_id: str,
        case_number: str,
        evidence_filename: str,
        evidence_file_id: str,
        relative_path: str | None = None,
        row_number: int | None = None,
        page_number: int | None = None,
        processing_job_id: str | None = None,
        source_sha256: str | None = None,
        is_ocr: bool = False,
        ocr_output_label: str | None = None,
        ocr_confidence_score: float | None = None,
        ocr_review_status: str | None = None,
    ) -> EvidenceCitation:
        missing_parts: list[str] = []
        if not evidence_file_id.strip():
            missing_parts.append("evidence_file_id")
        if not evidence_filename.strip():
            missing_parts.append("evidence_filename")
        if not source_sha256 or len(source_sha256.strip()) != 64:
            missing_parts.append("baseline_sha256")

        ocr_label = ocr_output_label
        if is_ocr and not ocr_label:
            ocr_label = "PROCESSED EXTRACT (OCR)"

        if missing_parts:
            return EvidenceCitation(
                citation_id=citation_id,
                case_number=case_number,
                evidence_filename=evidence_filename or "(unknown)",
                evidence_file_id=evidence_file_id or "(missing)",
                relative_path=relative_path,
                row_number=row_number,
                page_number=page_number,
                processing_job_id=processing_job_id,
                source_sha256=source_sha256,
                is_ocr=is_ocr,
                ocr_output_label=ocr_label,
                ocr_confidence_score=ocr_confidence_score,
                ocr_review_status=ocr_review_status,
                provenance_verified=False,
                unsupported_reason=(
                    f"Unsupported citation: missing {', '.join(missing_parts)}."
                ),
            )

        return EvidenceCitation(
            citation_id=citation_id,
            case_number=case_number,
            evidence_filename=evidence_filename,
            evidence_file_id=evidence_file_id,
            relative_path=relative_path,
            row_number=row_number,
            page_number=page_number,
            processing_job_id=processing_job_id,
            source_sha256=source_sha256,
            is_ocr=is_ocr,
            ocr_output_label=ocr_label,
            ocr_confidence_score=ocr_confidence_score,
            ocr_review_status=ocr_review_status,
            provenance_verified=True,
            unsupported_reason=None,
        )

    @staticmethod
    def filter_for_case(
        citations: list[EvidenceCitation], expected_case_number: str
    ) -> tuple[list[EvidenceCitation], list[str]]:
        """Verify every citation belongs to the active case number."""
        valid: list[EvidenceCitation] = []
        warnings: list[str] = []
        for cit in citations:
            if cit.case_number != expected_case_number:
                warnings.append(
                    f"Blocked citation referencing mismatched case '{cit.case_number}'."
                )
                continue
            if not cit.provenance_verified and cit.unsupported_reason:
                warnings.append(cit.unsupported_reason)
            if cit.is_ocr and cit.ocr_review_status != "ACCEPTED":
                warnings.append(
                    f"Citation '{cit.evidence_filename}' p.{cit.page_number or '?'} is OCR "
                    f"({cit.ocr_review_status or 'UNREVIEWED'}), not verified original text."
                )
            valid.append(cit)
        return valid, list(dict.fromkeys(warnings))
