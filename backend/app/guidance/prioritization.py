"""Transparent, criteria-based prioritization without opaque scores or guilt ranking."""

from __future__ import annotations

from app.guidance.contracts import GuidancePriority

_PRIORITY_RANK: dict[GuidancePriority, int] = {
    GuidancePriority.CRITICAL: 0,
    GuidancePriority.HIGH: 1,
    GuidancePriority.MEDIUM: 2,
    GuidancePriority.LOW: 3,
}


class GuidancePrioritizer:
    """Assigns explainable priority tiers from objective data/integrity/question criteria."""

    @staticmethod
    def resolve_priority(
        *,
        base_priority: GuidancePriority,
        has_integrity_risk: bool = False,
        has_data_quality_issue: bool = False,
        has_unreviewed_ocr: bool = False,
        is_missing_linked_records: bool = False,
        matches_selected_question: bool = False,
        is_time_sensitive: bool = False,
    ) -> tuple[GuidancePriority, str]:
        reasons: list[str] = []
        chosen = base_priority

        if has_integrity_risk:
            chosen = GuidancePriority.CRITICAL
            reasons.append("Evidence integrity baseline mismatch affects downstream reliability.")
        if has_data_quality_issue:
            if _PRIORITY_RANK[chosen] > _PRIORITY_RANK[GuidancePriority.HIGH]:
                chosen = GuidancePriority.HIGH
            reasons.append("Unresolved parsing/ambiguity or data-quality warning requires review.")
        if has_unreviewed_ocr:
            if _PRIORITY_RANK[chosen] > _PRIORITY_RANK[GuidancePriority.HIGH]:
                chosen = GuidancePriority.HIGH
            reasons.append("OCR extraction confidence/review status remains unverified.")
        if is_missing_linked_records:
            reasons.append("Required corroborating source records (e.g., CAF/NAT/UTR) are absent.")
        if matches_selected_question:
            if _PRIORITY_RANK[chosen] > _PRIORITY_RANK[GuidancePriority.HIGH]:
                chosen = GuidancePriority.HIGH
            reasons.append("Directly relevant to the selected investigation question.")
        if is_time_sensitive:
            reasons.append("Record retention or verification sequence is time-sensitive.")

        if not reasons:
            reasons.append(f"Standard deterministic verification tier ({chosen.value}).")

        return chosen, " ".join(reasons)[:512]

    @staticmethod
    def sort_key(priority: GuidancePriority, recommendation_key: str) -> tuple[int, str]:
        return (_PRIORITY_RANK[priority], recommendation_key)
