"""Rule-based recommendation generator driven by completeness, gaps, DQ, & analysis."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.provenance import deduplicate_source_refs
from app.database.analysis_models import AnalysisResultModel
from app.guidance.contracts import (
    CaseCompletenessReport,
    DataQualityItem,
    EvidenceGapItem,
    GuidanceQuestionType,
    GuidanceRecommendationItem,
)
from app.guidance.prioritization import GuidancePrioritizer
from app.guidance.rules import GuidanceRuleRegistry
from app.guidance.validation import RecommendationValidator


class RecommendationGenerator:
    """Generates neutral, explainable next-step verification recommendations."""

    def __init__(self, registry: GuidanceRuleRegistry | None = None) -> None:
        self._rules = registry or GuidanceRuleRegistry()

    def generate(
        self,
        session: Session,
        *,
        case_id: str,
        completeness: CaseCompletenessReport,
        gaps: list[EvidenceGapItem],
        dq_issues: list[DataQualityItem],
        focus_question: GuidanceQuestionType | None = None,
    ) -> list[GuidanceRecommendationItem]:
        recs: list[GuidanceRecommendationItem] = []

        gap_by_code = {g.gap_code: g for g in gaps}

        # 1. Evidence & Integrity Rules
        if "GAP-008" in gap_by_code:
            g = gap_by_code["GAP-008"]
            spec = self._rules.get("RULE-INT-001")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                has_integrity_risk=True,
                matches_selected_question=focus_question
                in {
                    GuidanceQuestionType.RECORDS_NEEDING_REVIEW,
                    GuidanceQuestionType.NEXT_VERIFICATION_STEPS,
                },
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_integrity_check",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Recheck Evidence Integrity Warnings Before Analysis",
                    description=(
                        f"{completeness.integrity_warnings_count} file(s) failed SHA-256 baseline "
                        "matching or readability checks."
                    ),
                    triggering_observation=g.detection_reason,
                    reason=(
                        "Subsequent parsing or analysis of modified source files risks inaccurate "
                        "findings unless integrity variance is verified or acknowledged."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Inspect affected files in Evidence Intake.",
                        "Re-hash original offline media to verify byte-level match.",
                        "Document formal IO acknowledgement only if lawful explanation exists.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=g.limitations,
                )
            )

        if "GAP-005" in gap_by_code:
            g = gap_by_code["GAP-005"]
            spec = self._rules.get("RULE-EVD-001")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                is_missing_linked_records=True,
                matches_selected_question=focus_question
                == GuidanceQuestionType.UNPROCESSED_FILES,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_process_pending_files",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Review and Process Remaining Unprocessed Case Files",
                    description=(
                        f"Identified {completeness.unprocessed_files_count} unparsed structured "
                        f"file(s) and {completeness.files_needing_ocr_count} file(s) needing OCR."
                    ),
                    triggering_observation=g.detection_reason,
                    reason=(
                        "Unprocessed evidence files may contain CDR, CAF, IPDR, or bank records "
                        "needed before conclusions can be evaluated."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Confirm file classifications in Evidence Intake.",
                        "Run deterministic parsing for structured CSV/XLSX/XLS/Text/PDF files.",
                        "Initiate local OCR for scanned PDFs/images if relevant.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=g.limitations,
                )
            )

        if "GAP-007" in gap_by_code:
            g = gap_by_code["GAP-007"]
            spec = self._rules.get("RULE-EVD-002")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                has_data_quality_issue=True,
                matches_selected_question=focus_question
                == GuidanceQuestionType.RECORDS_NEEDING_REVIEW,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_resolve_parse_errors",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Inspect Rejected Rows & Unconfirmed Column Mappings",
                    description=g.description,
                    triggering_observation=g.detection_reason,
                    reason=(
                        "Rejected records are excluded from numeric calculations; unconfirmed "
                        "mappings risk misinterpreting provider-specific columns."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Review rejected row previews in Evidence Parsing.",
                        "Confirm or correct ambiguous column mappings before re-importing.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=g.limitations,
                )
            )

        if "GAP-006" in gap_by_code:
            g = gap_by_code["GAP-006"]
            spec = self._rules.get("RULE-OCR-001")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                has_unreviewed_ocr=True,
                matches_selected_question=focus_question
                == GuidanceQuestionType.RECORDS_NEEDING_REVIEW,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_review_ocr_extracts",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Verify Low-Confidence & Unreviewed OCR Extracts",
                    description=g.description,
                    triggering_observation=g.detection_reason,
                    reason=(
                        "OCR extracts are processed approximations and remain excluded from "
                        "verified findings until reviewed by the Investigating Officer."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Open OCR Review and inspect low-confidence pages visually.",
                        "Accept accurate pages or submit an immutable reviewed text correction.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=g.limitations,
                )
            )

        # 2. CDR Verification Rules
        if "GAP-001" in gap_by_code or "GAP-002" in gap_by_code:
            g = gap_by_code.get("GAP-001") or gap_by_code["GAP-002"]
            spec = self._rules.get("RULE-CDR-001")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                is_missing_linked_records=True,
                is_time_sensitive=True,
                matches_selected_question=focus_question
                == GuidanceQuestionType.MISSING_INFORMATION,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_verify_cdr_subscriber",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Verify Subscriber Information for CDR Numbers",
                    description=(
                        "Subscriber information was not found in the currently processed "
                        "evidence for active CDR phone numbers."
                    ),
                    triggering_observation=g.detection_reason,
                    reason=(
                        "Verify subscriber details through lawful CAF verification before "
                        "drawing conclusions about phone ownership or usage."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Review top active CDR numbers in Analysis -> Contact Frequency.",
                        "Check whether CAF scans remain unprocessed in the evidence folder.",
                        "Prepare lawful IO verification request separately (app does not contact "
                        "telecom providers automatically).",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=(
                        "Registered subscriber identity does not prove handset possession during "
                        "individual calls."
                    ),
                )
            )

        if "GAP-009" in gap_by_code:
            g = gap_by_code["GAP-009"]
            spec = self._rules.get("RULE-CDR-003")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                has_data_quality_issue=True,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_cdr_missing_timestamps",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Examine Missing CDR Timestamp & Tower Fields",
                    description=g.description,
                    triggering_observation=g.detection_reason,
                    reason=(
                        "Rows without valid UTC timestamps cannot participate in chronological "
                        "sequencing or CDR-to-Bank correlation."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Inspect raw timestamp column formatting in the CDR CSV/XLSX source.",
                        "Run Cell Tower and IMEI/IMSI analysis to review device transitions.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=g.limitations,
                )
            )

        # 3. IPDR Rules
        if "GAP-003" in gap_by_code:
            g = gap_by_code["GAP-003"]
            spec = self._rules.get("RULE-IPDR-001")
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                is_missing_linked_records=True,
                is_time_sensitive=True,
                matches_selected_question=focus_question
                == GuidanceQuestionType.MISSING_INFORMATION,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_ipdr_nat_timestamps",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Verify IPDR Timestamps, Source/Dest IPs & NAT Metadata",
                    description=g.description,
                    triggering_observation=g.detection_reason,
                    reason=(
                        "Accurate UTC session windows and NAT port mappings are required before "
                        "checking related subscriber records."
                    ),
                    source_references=deduplicate_source_refs(g.source_references),
                    suggested_steps=[
                        "Confirm timezone settings on imported IPDR logs.",
                        "Review private-to-public NAT pairs in Investigation Analysis.",
                        "Request authorized ISP NAT/session clarification externally if missing.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=g.limitations,
                )
            )

        # 4. Bank Rules
        if "GAP-004" in gap_by_code or any(
            d.issue_type == "AMBIGUOUS_BANK_DIRECTION" for d in dq_issues
        ):
            g = gap_by_code.get("GAP-004")
            spec = self._rules.get("RULE-BANK-001")
            has_dq = any(d.issue_type == "AMBIGUOUS_BANK_DIRECTION" for d in dq_issues)
            prio, prio_reason = GuidancePrioritizer.resolve_priority(
                base_priority=spec.default_priority,
                has_data_quality_issue=has_dq,
                is_missing_linked_records=g is not None,
            )
            recs.append(
                GuidanceRecommendationItem(
                    recommendation_key="rec_verify_bank_refs_sequences",
                    rule_id=spec.rule_id,
                    rule_version=spec.rule_version,
                    title="Verify Bank Transaction References & Ambiguous Entries",
                    description=(
                        "Some bank records lack UTR/account references, intra-day times, or "
                        "have ambiguous debit/credit interpretation."
                    ),
                    triggering_observation=(
                        g.detection_reason if g else "dr_cr_ambiguous == True on parsed bank rows."
                    ),
                    reason=(
                        "Incomplete bank metadata weakens counterparty verification and prevents "
                        "precise intra-day sequence reconstruction."
                    ),
                    source_references=deduplicate_source_refs(g.source_references if g else []),
                    suggested_steps=[
                        "Verify UTR/UPI references and counterparties against full statements.",
                        "Confirm whether account-holder KYC/CAF details are present in case.",
                        "Resolve any flagged DR/CR ambiguous entries manually.",
                    ],
                    priority=prio,
                    priority_reason=prio_reason,
                    limitations=(
                        "App never contacts banks automatically and never infers debit/credit "
                        "direction when source layout is ambiguous."
                    ),
                )
            )

        # 5. Leverage existing Prompt 9 Analysis Results (without re-implementing algorithms!)
        analysis_rows = (
            session.execute(
                select(AnalysisResultModel).where(AnalysisResultModel.case_id == case_id)
            )
            .scalars()
            .all()
        )
        for res in analysis_rows:
            if res.result_key == "cdr_bank_correlation_summary" and res.finding_category == "POTENTIAL_INDICATOR":  # noqa: E501
                spec = self._rules.get("RULE-CORR-001")
                prio, prio_reason = GuidancePrioritizer.resolve_priority(
                    base_priority=spec.default_priority,
                    matches_selected_question=focus_question
                    == GuidanceQuestionType.UNVERIFIED_OBSERVATIONS,
                )
                recs.append(
                    GuidanceRecommendationItem(
                        recommendation_key="rec_verify_cdr_bank_temporal",
                        rule_id=spec.rule_id,
                        rule_version=spec.rule_version,
                        title="Verify Observed Temporal Overlaps Between Calls & Bank Entries",
                        description=(
                            "Events occurred within the selected time interval. This is a "
                            "temporal association and does not establish causation."
                        ),
                        triggering_observation=f"Analysis job {res.job_id} ({res.title})",
                        reason=(
                            "Temporal proximity requires independent verification of subscriber, "
                            "OTP/alert, and counterparty records."
                        ),
                        source_references=[],
                        suggested_steps=[
                            "Inspect exact vs date-only matches in Analysis Results.",
                            "Verify subscriber and bank account ownership independently.",
                        ],
                        priority=prio,
                        priority_reason=prio_reason,
                        limitations=(
                            "A time match does not prove a call caused or authorized a transaction."
                        ),
                    )
                )
                break

        recs.sort(key=lambda r: GuidancePrioritizer.sort_key(r.priority, r.recommendation_key))
        return RecommendationValidator.validate_all(recs)
