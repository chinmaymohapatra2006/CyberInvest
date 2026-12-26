"""Deterministic file change detection comparing baseline vs current observations.

Purpose:
    Distinguishes true content changes (SHA-256 mismatch) from metadata-only
    timestamp drift, size changes, type changes, missing files, and unreadable files
    while never overwriting the original baseline hash.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.schemas.evidence import EvidenceCategory, IntegrityStatus


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


@dataclass(frozen=True)
class FileChangeAssessment:
    """Outcome of comparing an existing inventoried file against a new observation."""

    integrity_status: IntegrityStatus
    has_warning: bool
    requires_acknowledgement: bool
    detail: str | None


def assess_file_change(
    *,
    baseline_sha256: str | None,
    baseline_size_bytes: int,
    baseline_modified_at: datetime | None,
    baseline_category: EvidenceCategory,
    observed_sha256: str,
    observed_size_bytes: int,
    observed_modified_at: datetime | None,
    observed_category: EvidenceCategory,
) -> FileChangeAssessment:
    """Compare preserved baseline against newly computed SHA-256 and metadata."""
    if baseline_sha256 is None:
        return FileChangeAssessment(
            integrity_status=IntegrityStatus.MATCH,
            has_warning=False,
            requires_acknowledgement=False,
            detail="Baseline SHA-256 established.",
        )

    notes: list[str] = []
    if observed_category != baseline_category:
        notes.append(
            f"Detected category changed from {baseline_category.value} "
            f"to {observed_category.value}."
        )
    if observed_size_bytes != baseline_size_bytes:
        notes.append(
            f"File size changed from {baseline_size_bytes} to {observed_size_bytes} bytes."
        )

    prev_mtime = _as_utc_opt(baseline_modified_at)
    new_mtime = _as_utc_opt(observed_modified_at)
    if prev_mtime != new_mtime:
        notes.append("File modification timestamp changed since baseline.")

    if observed_sha256 != baseline_sha256:
        notes.insert(0, "SHA-256 hash differs from original recorded baseline.")
        return FileChangeAssessment(
            integrity_status=IntegrityStatus.CHANGED,
            has_warning=True,
            requires_acknowledgement=True,
            detail=" ".join(notes),
        )

    # Bytes match baseline; report metadata-only mtime drift as a non-content note if present.
    if notes:
        return FileChangeAssessment(
            integrity_status=IntegrityStatus.MATCH,
            has_warning=True,
            requires_acknowledgement=False,
            detail="SHA-256 matches baseline; " + " ".join(notes),
        )

    return FileChangeAssessment(
        integrity_status=IntegrityStatus.MATCH,
        has_warning=False,
        requires_acknowledgement=False,
        detail="SHA-256 matches recorded baseline.",
    )
