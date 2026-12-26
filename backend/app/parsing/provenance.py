"""Source provenance attachment service.

Purpose:
    Builds immutable provenance dictionaries attached to every extracted and
    rejected record so future investigation queries trace directly back to the
    exact source file, SHA-256 baseline, processing job, and row/page number.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any

from app.parsing.contracts import ExtractedRowPayload, ProvenanceContext


def build_common_record_kwargs(
    provenance: ProvenanceContext,
    candidate: ExtractedRowPayload,
) -> dict[str, Any]:
    """Build mandatory provenance columns shared across all extracted tables."""
    return {
        "id": str(uuid.uuid4()),
        "case_id": provenance.case_id,
        "job_id": provenance.job_id,
        "evidence_file_id": provenance.evidence_file_id,
        "source_filename": provenance.source_filename[:255],
        "source_relative_path": provenance.source_relative_path,
        "source_row_number": candidate.source_row_number,
        "source_page_number": candidate.source_page_number,
        "parser_name": provenance.parser_name,
        "parser_version": provenance.parser_version,
        "source_sha256": provenance.source_sha256,
        "processed_at": provenance.processed_at,
        "validation_outcome": candidate.outcome.value,
        "validation_notes": (
            candidate.validation_notes[:512] if candidate.validation_notes else None
        ),
        "extra_fields_json": json.dumps(
            candidate.extra_fields, sort_keys=True, ensure_ascii=True, default=str
        ),
    }


def make_provenance_context(
    *,
    case_id: str,
    evidence_file_id: str,
    source_filename: str,
    source_relative_path: str,
    source_sha256: str,
    parser_name: str,
    parser_version: str,
    job_id: str,
    processed_at: datetime,
) -> ProvenanceContext:
    """Create validated ProvenanceContext."""
    if not source_sha256 or len(source_sha256) != 64:
        raise ValueError("Verified SHA-256 digest is mandatory for provenance.")
    return ProvenanceContext(
        case_id=case_id,
        evidence_file_id=evidence_file_id,
        source_filename=source_filename,
        source_relative_path=source_relative_path,
        source_sha256=source_sha256,
        parser_name=parser_name,
        parser_version=parser_version,
        job_id=job_id,
        processed_at=processed_at,
    )
