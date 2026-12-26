"""Structured deterministic handler for supported investigation guidance questions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.guidance.contracts import (
    CaseCompletenessReport,
    DataQualityItem,
    EvidenceGapItem,
    GuidanceQuestionType,
    GuidanceRecommendationItem,
)


@dataclass(frozen=True)
class StructuredQuestionResponse:
    """Deterministic answer to a structured question or honest UNSUPPORTED notice."""

    supported: bool
    question_key: str | None
    headline: str
    answer_points: list[str]
    related_items: list[dict[str, Any]]
    limitations: str


_QUESTION_PATTERNS: tuple[tuple[tuple[str, ...], GuidanceQuestionType], ...] = (
    (
        ("what information is missing", "missing info", "missing evidence", "what is missing"),
        GuidanceQuestionType.MISSING_INFORMATION,
    ),
    (
        ("which records need review", "needs review", "ocr review", "review next"),
        GuidanceQuestionType.RECORDS_NEEDING_REVIEW,
    ),
    (
        ("what should i verify next", "next step", "recommendations", "what next"),
        GuidanceQuestionType.NEXT_VERIFICATION_STEPS,
    ),
    (
        ("inconsistenc", "contradict", "conflict", "mismatch"),
        GuidanceQuestionType.RECORD_INCONSISTENCIES,
    ),
    (
        ("unprocessed", "not processed", "pending files"),
        GuidanceQuestionType.UNPROCESSED_FILES,
    ),
    (
        ("additional verification", "verify", "observations"),
        GuidanceQuestionType.UNVERIFIED_OBSERVATIONS,
    ),
)


class DeterministicQuestionHandler:
    """Answers supported investigation questions strictly from deterministic state."""

    @staticmethod
    def resolve_question_type(
        question_type: GuidanceQuestionType | None,
        question_text: str | None,
    ) -> GuidanceQuestionType | None:
        if question_type is not None:
            return question_type
        if not question_text or not question_text.strip():
            return None
        cleaned = " ".join(question_text.strip().lower().split())
        for triggers, qtype in _QUESTION_PATTERNS:
            if any(t in cleaned for t in triggers):
                return qtype
        return None

    @staticmethod
    def answer(
        *,
        qtype: GuidanceQuestionType | None,
        raw_question: str | None,
        completeness: CaseCompletenessReport,
        gaps: list[EvidenceGapItem],
        dq_issues: list[DataQualityItem],
        recommendations: list[GuidanceRecommendationItem],
    ) -> StructuredQuestionResponse:
        if qtype is None:
            return StructuredQuestionResponse(
                supported=False,
                question_key=None,
                headline="Unsupported Question Outside Deterministic Rules",
                answer_points=[
                    (
                        "Deterministic guidance cannot interpret open-ended natural-language "
                        "questions without a future AI language model."
                    ),
                    f"Preserved query text: {(raw_question or '').strip()[:200]}",
                    (
                        "Select one of the supported deterministic questions: MISSING_INFORMATION, "
                        "RECORDS_NEEDING_REVIEW, NEXT_VERIFICATION_STEPS, RECORD_INCONSISTENCIES, "
                        "UNPROCESSED_FILES, or UNVERIFIED_OBSERVATIONS."
                    ),
                ],
                related_items=[],
                limitations="No answer was invented or guessed for an unsupported query.",
            )

        if qtype == GuidanceQuestionType.MISSING_INFORMATION:
            points = [
                f"Missing evidence categories (currently 0 accepted rows): "
                f"{', '.join(completeness.missing_categories) or 'None'}.",
                *[f"[{g.gap_code}] {g.title}: {g.description}" for g in gaps],
            ]
            return StructuredQuestionResponse(
                supported=True,
                question_key=qtype.value,
                headline="Missing Evidence Categories & Detected Evidence Gaps",
                answer_points=points,
                related_items=[
                    {"gap_code": g.gap_code, "title": g.title, "severity": g.severity.value}
                    for g in gaps
                ],
                limitations=completeness.limitations,
            )

        if qtype == GuidanceQuestionType.RECORDS_NEEDING_REVIEW:
            points = [
                f"OCR pages awaiting IO review: {completeness.ocr_unreviewed_pages} "
                f"(low confidence: {completeness.ocr_low_confidence_pages}).",
                f"Rejected source rows: {completeness.rejected_records_count}; "
                f"Unconfirmed column mappings: {completeness.unconfirmed_mappings_count}.",
                *[
                    f"[{d.issue_type}] {d.title}"
                    for d in dq_issues
                    if d.issue_type
                    in {
                        "UNREVIEWED_OCR_RESULTS",
                        "UNRESOLVED_VALIDATION_ERRORS",
                        "AMBIGUOUS_BANK_DIRECTION",
                    }
                ],
            ]
            return StructuredQuestionResponse(
                supported=True,
                question_key=qtype.value,
                headline="Records Requiring Investigating Officer Review",
                answer_points=points,
                related_items=[
                    {"issue_key": d.issue_key, "title": d.title, "severity": d.severity.value}
                    for d in dq_issues
                ],
                limitations="Review flags reflect technical quality thresholds, not case guilt.",
            )

        if qtype == GuidanceQuestionType.RECORD_INCONSISTENCIES:
            if not dq_issues:
                points = ["Zero cross-record contradictions or quality warnings were detected."]
            else:
                points = [f"[{d.issue_type}] {d.title}: {d.description}" for d in dq_issues]
            return StructuredQuestionResponse(
                supported=True,
                question_key=qtype.value,
                headline=f"Data Quality & Cross-Record Inconsistencies ({len(dq_issues)})",
                answer_points=points,
                related_items=[
                    {
                        "issue_key": d.issue_key,
                        "issue_type": d.issue_type,
                        "title": d.title,
                        "sources_count": len(d.conflicting_sources),
                    }
                    for d in dq_issues
                ],
                limitations="Conflicting records are never merged or overwritten automatically.",
            )

        if qtype == GuidanceQuestionType.UNPROCESSED_FILES:
            return StructuredQuestionResponse(
                supported=True,
                question_key=qtype.value,
                headline="Unprocessed Evidence Files Summary",
                answer_points=[
                    f"Total inventoried files: {completeness.total_inventoried_files}.",
                    f"Unparsed structured files: {completeness.unprocessed_files_count}.",
                    f"Scanned/image files awaiting local OCR: "
                    f"{completeness.files_needing_ocr_count}.",
                ],
                related_items=[],
                limitations="Not all files inside a folder are necessarily relevant evidence.",
            )

        # NEXT_VERIFICATION_STEPS or UNVERIFIED_OBSERVATIONS
        return StructuredQuestionResponse(
            supported=True,
            question_key=qtype.value,
            headline=f"Prioritized Next-Step Verifications ({len(recommendations)})",
            answer_points=[
                f"[{r.priority.value}] {r.title} ({r.rule_id} v{r.rule_version}) — {r.reason}"
                for r in recommendations
            ]
            or ["No open verification recommendations detected on current case state."],
            related_items=[
                {
                    "recommendation_key": r.recommendation_key,
                    "title": r.title,
                    "priority": r.priority.value,
                    "rule_id": r.rule_id,
                }
                for r in recommendations
            ],
            limitations="Recommendations guide independent IO verification only.",
        )
