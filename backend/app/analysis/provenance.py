"""Provenance construction, verification, and unsupported-conclusion protection."""

from __future__ import annotations

import string
from dataclasses import replace

from app.analysis.contracts import AnalysisFinding, AnalysisSourceRef, FindingCategory

_HEX_CHARS = frozenset(string.hexdigits)


def is_valid_sha256(value: str | None) -> bool:
    """Verify 64-character hexadecimal SHA-256 format."""
    if not value:
        return False
    stripped = value.strip()
    return len(stripped) == 64 and all(ch in _HEX_CHARS for ch in stripped)


def build_source_ref(
    *,
    record_id: str,
    record_type: str,
    case_id: str,
    case_number: str | None,
    evidence_file_id: str | None,
    source_filename: str | None,
    source_relative_path: str | None,
    row_number: int | None,
    page_number: int | None,
    source_sha256: str | None,
    processing_job_id: str | None,
    timestamp_iso: str | None = None,
) -> AnalysisSourceRef:
    """Build and verify provenance reference without ever fabricating missing fields."""
    missing: list[str] = []
    if not record_id or not record_id.strip():
        missing.append("record_id")
    if not evidence_file_id or not evidence_file_id.strip():
        missing.append("evidence_file_id")
    if not source_filename or not source_filename.strip():
        missing.append("source_filename")
    if not is_valid_sha256(source_sha256):
        missing.append("source_sha256")
    if row_number is None and page_number is None:
        missing.append("row_or_page_number")

    if missing:
        reason = f"Missing provenance metadata: {', '.join(missing)}."
        return AnalysisSourceRef(
            record_id=record_id or "(missing)",
            record_type=record_type,
            case_id=case_id,
            case_number=case_number,
            evidence_file_id=evidence_file_id or "(missing)",
            source_filename=source_filename or "(unknown)",
            source_relative_path=source_relative_path,
            row_number=row_number,
            page_number=page_number,
            source_sha256=source_sha256,
            processing_job_id=processing_job_id,
            timestamp_iso=timestamp_iso,
            provenance_verified=False,
            unsupported_reason=reason,
        )

    return AnalysisSourceRef(
        record_id=record_id.strip(),
        record_type=record_type,
        case_id=case_id,
        case_number=case_number,
        evidence_file_id=evidence_file_id.strip(),
        source_filename=source_filename.strip(),
        source_relative_path=source_relative_path,
        row_number=row_number,
        page_number=page_number,
        source_sha256=source_sha256.strip().lower(),
        processing_job_id=processing_job_id,
        timestamp_iso=timestamp_iso,
        provenance_verified=True,
        unsupported_reason=None,
    )


def deduplicate_source_refs(
    refs: list[AnalysisSourceRef],
    *,
    max_refs: int = 200,
) -> list[AnalysisSourceRef]:
    """Deterministically deduplicate source references while bounding JSON storage size."""
    seen: set[tuple[str, int | None, int | None]] = set()
    unique: list[AnalysisSourceRef] = []
    for ref in sorted(
        refs,
        key=lambda r: (
            r.case_id,
            r.evidence_file_id,
            r.row_number if r.row_number is not None else -1,
            r.page_number if r.page_number is not None else -1,
            r.record_id,
        ),
    ):
        key = (ref.evidence_file_id, ref.row_number, ref.page_number)
        if key in seen:
            continue
        seen.add(key)
        unique.append(ref)
        if len(unique) >= max_refs:
            break
    return unique


def enforce_finding_provenance(finding: AnalysisFinding) -> AnalysisFinding:
    """Downgrade findings lacking verified source provenance to INSUFFICIENT_DATA."""
    if finding.finding_category == FindingCategory.INSUFFICIENT_DATA:
        return finding

    verified_refs = [ref for ref in finding.source_references if ref.provenance_verified]
    if verified_refs and finding.input_record_ids:
        return finding

    # Never emit evidence-backed observations without verified source provenance.
    note = finding.data_quality_note or ""
    extra = (
        "Marked unsupported: underlying records lacked complete source provenance "
        "(file ID, row/page reference, or valid SHA-256 baseline)."
    )
    combined_note = f"{note} {extra}".strip() if note else extra
    return replace(
        finding,
        finding_category=FindingCategory.INSUFFICIENT_DATA,
        data_quality_note=combined_note,
        result_payload={
            **finding.result_payload,
            "provenance_complete": False,
        },
    )
