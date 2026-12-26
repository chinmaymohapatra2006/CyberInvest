"""Unit tests for guidance rules, prioritization, neutrality, provenance, & Q&A."""

from __future__ import annotations

import pytest

from app.analysis.contracts import AnalysisSourceRef
from app.guidance import (
    CaseCompletenessReport,
    DataQualityItem,
    DeterministicQuestionHandler,
    EvidenceGapItem,
    GuidancePrioritizer,
    GuidancePriority,
    GuidanceQuestionType,
    GuidanceRecommendationItem,
    GuidanceRuleRegistry,
    RecommendationValidator,
)


def _verified_ref() -> AnalysisSourceRef:
    return AnalysisSourceRef(
        record_id="rec-1",
        record_type="CDR",
        case_id="case-1",
        case_number="CR-1/2026",
        evidence_file_id="ev-1",
        source_filename="cdr.csv",
        source_relative_path="cdr.csv",
        row_number=2,
        page_number=None,
        source_sha256="a" * 64,
        processing_job_id="pjob-1",
        provenance_verified=True,
    )


def test_rule_registry_prioritizer_and_neutrality_validation() -> None:
    registry = GuidanceRuleRegistry()
    assert len(registry.list_rules()) >= 10
    assert registry.get("RULE-INT-001").rule_version == "1.0.0"

    prio, reason = GuidancePrioritizer.resolve_priority(
        base_priority=GuidancePriority.MEDIUM,
        has_integrity_risk=True,
        has_data_quality_issue=True,
    )
    assert prio == GuidancePriority.CRITICAL
    assert "integrity" in reason.lower()

    valid_rec = GuidanceRecommendationItem(
        recommendation_key="rec_test_1",
        rule_id="RULE-CDR-001",
        rule_version="1.0.0",
        title="Verify Subscriber Information for CDR Numbers",
        description="Subscriber information was not found in currently processed evidence.",
        triggering_observation="cdr_count > 0 and caf_count == 0",
        reason="Verify subscriber details before drawing conclusions.",
        source_references=[_verified_ref()],
        suggested_steps=["Inspect CAF records manually."],
        priority=GuidancePriority.HIGH,
        priority_reason="Missing linked CAF records.",
        limitations="Does not prove handset possession.",
    )
    assert len(RecommendationValidator.validate_all([valid_rec])) == 1

    # Neutrality guard blocks guilt/accusation wording
    bad_rec = GuidanceRecommendationItem(
        recommendation_key="rec_bad_wording",
        rule_id="RULE-CDR-001",
        rule_version="1.0.0",
        title="Subject is guilty based on calls",
        description="This proves criminal involvement.",
        triggering_observation="CDR present",
        reason="Suspicious",
        source_references=[_verified_ref()],
        suggested_steps=["Arrest immediately"],
        priority=GuidancePriority.HIGH,
        priority_reason="Risk",
        limitations="None",
    )
    with pytest.raises(ValueError, match="neutrality"):
        RecommendationValidator.validate_all([bad_rec])

    # Unverified provenance guard blocks fabricated/incomplete citations
    unverified_ref = AnalysisSourceRef(
        record_id="r2",
        record_type="CDR",
        case_id="case-1",
        case_number="CR-1/2026",
        evidence_file_id="(missing)",
        source_filename="(unknown)",
        source_relative_path=None,
        row_number=None,
        page_number=None,
        source_sha256=None,
        processing_job_id=None,
        provenance_verified=False,
        unsupported_reason="Missing evidence_file_id",
    )
    bad_prov = GuidanceRecommendationItem(
        recommendation_key="rec_bad_prov",
        rule_id="RULE-CDR-001",
        rule_version="1.0.0",
        title="Verify CDR Number",
        description="Subscriber information was not found.",
        triggering_observation="CDR count > 0",
        reason="Verification needed.",
        source_references=[unverified_ref],
        suggested_steps=["Check CAF"],
        priority=GuidancePriority.MEDIUM,
        priority_reason="Standard tier",
        limitations="Requires CAF.",
    )
    with pytest.raises(ValueError, match="unverified provenance"):
        RecommendationValidator.validate_all([bad_prov])


def test_deterministic_question_handler_and_unsupported_queries() -> None:
    comp = CaseCompletenessReport(
        case_id="case-1",
        available_categories=["CDR"],
        missing_categories=["CAF", "IPDR", "BANK", "SCANNED_OCR"],
        total_inventoried_files=2,
        unprocessed_files_count=1,
        files_needing_ocr_count=0,
        integrity_warnings_count=0,
        cdr_count=5,
        ipdr_count=0,
        caf_count=0,
        bank_count=0,
        rejected_records_count=1,
        unconfirmed_mappings_count=1,
        ocr_total_pages=2,
        ocr_low_confidence_pages=1,
        ocr_unreviewed_pages=2,
        completed_analysis_jobs=0,
        data_quality_warnings=["1 file unparsed."],
        assessment_criteria=["Evaluated case tables."],
        limitations="Missing categories do not prove concealment.",
    )
    gaps = [
        EvidenceGapItem(
            gap_code="GAP-001",
            rule_id="RULE-CDR-001",
            rule_version="1.0.0",
            title="CDR Present Without CAF",
            description="No CAF records parsed.",
            detection_reason="cdr_count > 0 and caf_count == 0",
            severity=GuidancePriority.HIGH,
            recommended_action="Check CAF intake.",
            limitations="Not acquired yet.",
            source_references=[_verified_ref()],
        )
    ]
    dqs = [
        DataQualityItem(
            issue_key="dq_1",
            issue_type="UNREVIEWED_OCR_RESULTS",
            severity=GuidancePriority.HIGH,
            title="Unreviewed OCR",
            description="2 pages pending.",
            conflicting_sources=[],
            limitations="Automated OCR.",
        )
    ]

    q_missing = DeterministicQuestionHandler.resolve_question_type(
        None, "What information is missing from this case?"
    )
    assert q_missing == GuidanceQuestionType.MISSING_INFORMATION
    ans_missing = DeterministicQuestionHandler.answer(
        qtype=q_missing,
        raw_question="What information is missing from this case?",
        completeness=comp,
        gaps=gaps,
        dq_issues=dqs,
        recommendations=[],
    )
    assert ans_missing.supported is True
    assert any("GAP-001" in p for p in ans_missing.answer_points)

    # Unsupported open-ended question must fail honestly without hallucination
    q_unsup = DeterministicQuestionHandler.resolve_question_type(
        None, "Tell me who committed the crime and predict their motive"
    )
    assert q_unsup is None
    ans_unsup = DeterministicQuestionHandler.answer(
        qtype=q_unsup,
        raw_question="Tell me who committed the crime and predict their motive",
        completeness=comp,
        gaps=gaps,
        dq_issues=dqs,
        recommendations=[],
    )
    assert ans_unsup.supported is False
    assert "cannot interpret open-ended" in ans_unsup.answer_points[0].lower()
