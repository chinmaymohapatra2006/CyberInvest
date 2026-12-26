"""Deterministic evidence-gap detection rules over verified case evidence."""

from __future__ import annotations

import json

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.analysis.contracts import AnalysisSourceRef, normalize_phone_identifier
from app.analysis.provenance import build_source_ref, deduplicate_source_refs
from app.database.evidence_models import EvidenceFileModel
from app.database.ocr_models import OcrPageResultModel
from app.database.parsing_models import (
    ColumnMappingModel,
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
    ProcessingFileSummaryModel,
    RejectedRecordModel,
)
from app.guidance.contracts import (
    CaseCompletenessReport,
    EvidenceGapItem,
    GuidancePriority,
)


def _ref_from_parsed(
    row: object, rec_type: str, case_id: str, case_number: str
) -> AnalysisSourceRef:
    return build_source_ref(
        record_id=str(getattr(row, "id", "")),
        record_type=rec_type,
        case_id=case_id,
        case_number=case_number,
        evidence_file_id=getattr(row, "evidence_file_id", None),
        source_filename=getattr(row, "source_filename", None),
        source_relative_path=getattr(row, "source_relative_path", None),
        row_number=getattr(row, "source_row_number", None),
        page_number=getattr(row, "source_page_number", None),
        source_sha256=getattr(row, "source_sha256", None),
        processing_job_id=getattr(row, "job_id", None),
    )


def _ref_from_evidence_file(ev: EvidenceFileModel, case_number: str) -> AnalysisSourceRef:
    return build_source_ref(
        record_id=ev.id,
        record_type="FILE",
        case_id=ev.case_id,
        case_number=case_number,
        evidence_file_id=ev.id,
        source_filename=ev.filename,
        source_relative_path=ev.relative_path,
        row_number=1,
        page_number=None,
        source_sha256=ev.baseline_sha256 or ("0" * 64),
        processing_job_id=ev.last_seen_scan_id,
    )


class EvidenceGapDetector:
    """Identifies missing linked records, incomplete fields, & unreviewed artifacts."""

    RULE_VERSION = "1.0.0"

    @classmethod
    def detect(
        cls,
        session: Session,
        case_id: str,
        case_number: str,
        completeness: CaseCompletenessReport,
    ) -> list[EvidenceGapItem]:
        gaps: list[EvidenceGapItem] = []

        # GAP-008: Evidence integrity anomalies (check first; impacts downstream trust)
        bad_files = (
            session.execute(
                select(EvidenceFileModel)
                .where(
                    EvidenceFileModel.case_id == case_id,
                    EvidenceFileModel.integrity_status.in_(
                        ["CHANGED", "MISSING", "UNREADABLE", "VERIFICATION_ERROR"]
                    ),
                )
                .limit(25)
            )
            .scalars()
            .all()
        )
        if bad_files:
            gaps.append(
                EvidenceGapItem(
                    gap_code="GAP-008",
                    rule_id="RULE-GAP-INTEGRITY",
                    rule_version=cls.RULE_VERSION,
                    title="Evidence Baseline Integrity Verification Failed or Changed",
                    description=(
                        f"{len(bad_files)} inventoried file(s) no longer match their recorded "
                        "SHA-256 baseline hash or could not be read."
                    ),
                    detection_reason="EvidenceFileModel.integrity_status != 'MATCH'.",
                    severity=GuidancePriority.CRITICAL,
                    recommended_action=(
                        "Reverify file integrity against offline backup/seizure media and "
                        "record explicit IO acknowledgement if lawful modification occurred."
                    ),
                    limitations=(
                        "Hash mismatch may reflect legitimate post-intake drive changes or "
                        "transfer errors; it does not establish tampering automatically."
                    ),
                    source_references=deduplicate_source_refs(
                        [_ref_from_evidence_file(f, case_number) for f in bad_files]
                    ),
                )
            )

        # GAP-001 & GAP-002: CDR present without CAF / numbers missing CAF match
        if completeness.cdr_count > 0:
            sample_cdrs = (
                session.execute(
                    select(ParsedCdrRecordModel)
                    .where(
                        ParsedCdrRecordModel.case_id == case_id,
                        ParsedCdrRecordModel.validation_outcome != "REJECTED",
                    )
                    .limit(500)
                )
                .scalars()
                .all()
            )
            cafs = (
                session.execute(
                    select(ParsedCafRecordModel).where(
                        ParsedCafRecordModel.case_id == case_id,
                        ParsedCafRecordModel.validation_outcome != "REJECTED",
                    )
                )
                .scalars()
                .all()
            )
            cdr_refs = deduplicate_source_refs(
                [_ref_from_parsed(r, "CDR", case_id, case_number) for r in sample_cdrs[:25]]
            )
            if not cafs:
                gaps.append(
                    EvidenceGapItem(
                        gap_code="GAP-001",
                        rule_id="RULE-GAP-CDR-NO-CAF",
                        rule_version=cls.RULE_VERSION,
                        title="CDR Records Present Without Subscriber CAF Records",
                        description=(
                            f"Case contains {completeness.cdr_count} accepted CDR row(s), "
                            "but zero Customer Application Form (CAF) records are parsed."
                        ),
                        detection_reason="cdr_count > 0 and caf_count == 0 in active case.",
                        severity=GuidancePriority.HIGH,
                        recommended_action=(
                            "Verify whether CAF subscriber documents exist in evidence intake or "
                            "request official subscriber verification through approved IO channels."
                        ),
                        limitations=(
                            "Absence of CAF records does not imply concealment; CAF files may "
                            "not yet be acquired or processed."
                        ),
                        source_references=cdr_refs,
                    )
                )
            else:
                caf_nums = {
                    (normalize_phone_identifier(c.mobile_number_norm or c.mobile_number_raw) or "")
                    for c in cafs
                } - {""}
                missing_cdr_phones: list[str] = []
                seen_phones: set[str] = set()
                for row in sample_cdrs:
                    for raw_num in (
                        row.calling_number_norm or row.calling_number_raw,
                        row.called_number_norm or row.called_number_raw,
                    ):
                        norm = normalize_phone_identifier(raw_num)
                        if norm and norm not in seen_phones:
                            seen_phones.add(norm)
                            if norm not in caf_nums and len(missing_cdr_phones) < 20:
                                missing_cdr_phones.append(norm)
                if missing_cdr_phones:
                    gaps.append(
                        EvidenceGapItem(
                            gap_code="GAP-002",
                            rule_id="RULE-GAP-UNMATCHED-NUMBERS",
                            rule_version=cls.RULE_VERSION,
                            title="CDR Phone Numbers Lack Matching CAF Subscriber Records",
                            description=(
                                f"Observed {len(missing_cdr_phones)} phone number(s) in CDRs "
                                f"(e.g., {', '.join(missing_cdr_phones[:5])}) with no matching "
                                "CAF record in currently processed case files."
                            ),
                            detection_reason=(
                                "Normalized CDR phone identifiers absent from ParsedCafRecordModel."
                            ),
                            severity=GuidancePriority.MEDIUM,
                            recommended_action=(
                                "Prioritize key target/frequent CDR numbers and verify whether "
                                "CAF subscriber records are required for those numbers."
                            ),
                            limitations=(
                                "Counterparty numbers outside the investigating scope often lack "
                                "CAF records in an active case folder."
                            ),
                            source_references=cdr_refs,
                        )
                    )

            # Missing CDR timestamps check
            missing_ts_cdrs = (
                session.execute(
                    select(ParsedCdrRecordModel)
                    .where(
                        ParsedCdrRecordModel.case_id == case_id,
                        ParsedCdrRecordModel.validation_outcome != "REJECTED",
                        ParsedCdrRecordModel.call_timestamp_utc.is_(None),
                    )
                    .limit(25)
                )
                .scalars()
                .all()
            )
            if missing_ts_cdrs:
                gaps.append(
                    EvidenceGapItem(
                        gap_code="GAP-009",
                        rule_id="RULE-GAP-CDR-MISSING-TS",
                        rule_version=cls.RULE_VERSION,
                        title="CDR Records Contain Missing or Unparsed Timestamps",
                        description=(
                            f"Detected >= {len(missing_ts_cdrs)} CDR row(s) missing valid UTC "
                            "call timestamps, limiting chronological & bank correlation."
                        ),
                        detection_reason="ParsedCdrRecordModel.call_timestamp_utc IS NULL.",
                        severity=GuidancePriority.MEDIUM,
                        recommended_action=(
                            "Inspect source CDR date/time column mappings and raw date strings."
                        ),
                        limitations="Partial CDR exports or header shifts can drop timestamps.",
                        source_references=deduplicate_source_refs(
                            [
                                _ref_from_parsed(r, "CDR", case_id, case_number)
                                for r in missing_ts_cdrs
                            ]
                        ),
                    )
                )

        # GAP-003: IPDR missing timestamps or NAT details
        if completeness.ipdr_count > 0:
            incomplete_ipdr = (
                session.execute(
                    select(ParsedIpdrRecordModel)
                    .where(
                        ParsedIpdrRecordModel.case_id == case_id,
                        ParsedIpdrRecordModel.validation_outcome != "REJECTED",
                        or_(
                            ParsedIpdrRecordModel.session_start_utc.is_(None),
                            ParsedIpdrRecordModel.nat_info.is_(None),
                        ),
                    )
                    .limit(25)
                )
                .scalars()
                .all()
            )
            if incomplete_ipdr:
                gaps.append(
                    EvidenceGapItem(
                        gap_code="GAP-003",
                        rule_id="RULE-GAP-IPDR-INCOMPLETE",
                        rule_version=cls.RULE_VERSION,
                        title="IPDR Sessions Missing Timestamps or NAT Attribution Metadata",
                        description=(
                            f"Detected >= {len(incomplete_ipdr)} IPDR session row(s) missing "
                            "UTC start timestamps or NAT mapping fields."
                        ),
                        detection_reason="session_start_utc IS NULL OR nat_info IS NULL.",
                        severity=GuidancePriority.MEDIUM,
                        recommended_action=(
                            "Review IPDR column mapping for timezone/NAT fields and verify CGNAT "
                            "translation logs from the service provider if attribution is needed."
                        ),
                        limitations=(
                            "IPv4 public addresses without timestamps/NAT ports cannot be tied "
                            "uniquely to a single subscriber session."
                        ),
                        source_references=deduplicate_source_refs(
                            [
                                _ref_from_parsed(r, "IPDR", case_id, case_number)
                                for r in incomplete_ipdr
                            ]
                        ),
                    )
                )

        # GAP-004: Bank transactions missing references or time-of-day
        if completeness.bank_count > 0:
            incomplete_bank = (
                session.execute(
                    select(ParsedBankTransactionModel)
                    .where(
                        ParsedBankTransactionModel.case_id == case_id,
                        ParsedBankTransactionModel.validation_outcome != "REJECTED",
                        or_(
                            ParsedBankTransactionModel.utr_reference.is_(None),
                            ParsedBankTransactionModel.account_reference.is_(None),
                            ParsedBankTransactionModel.txn_time_raw.is_(None),
                        ),
                    )
                    .limit(25)
                )
                .scalars()
                .all()
            )
            if incomplete_bank:
                gaps.append(
                    EvidenceGapItem(
                        gap_code="GAP-004",
                        rule_id="RULE-GAP-BANK-INCOMPLETE",
                        rule_version=cls.RULE_VERSION,
                        title="Bank Transactions Have Incomplete References or Missing Clock Time",
                        description=(
                            f"Detected >= {len(incomplete_bank)} bank row(s) missing UTR/reference "
                            "identifiers, account reference, or intra-day transaction time."
                        ),
                        detection_reason=(
                            "utr_reference IS NULL OR account_reference IS NULL OR "
                            "txn_time_raw IS NULL."
                        ),
                        severity=GuidancePriority.MEDIUM,
                        recommended_action=(
                            "Verify complete bank statement exports (UTR/IMPS/UPI refs) before "
                            "relying on minute-level call-to-transaction correlation."
                        ),
                        limitations=(
                            "Many standard bank PDF statements omit exact second-level clock "
                            "timestamps; missing time requires date-only caution."
                        ),
                        source_references=deduplicate_source_refs(
                            [
                                _ref_from_parsed(r, "BANK", case_id, case_number)
                                for r in incomplete_bank
                            ]
                        ),
                    )
                )

        # GAP-005: Unprocessed inventoried files
        if completeness.unprocessed_files_count > 0 or completeness.files_needing_ocr_count > 0:
            parsed_ids = set(
                session.execute(
                    select(ProcessingFileSummaryModel.evidence_file_id).where(
                        ProcessingFileSummaryModel.case_id == case_id,
                        ProcessingFileSummaryModel.status.in_(
                            ["COMPLETED", "COMPLETED_WITH_WARNINGS"]
                        ),
                    )
                )
                .scalars()
                .all()
            )
            unproc_files = [
                ev
                for ev in session.execute(
                    select(EvidenceFileModel).where(EvidenceFileModel.case_id == case_id)
                )
                .scalars()
                .all()
                if ev.id not in parsed_ids and ev.detected_category != "UNSUPPORTED"
            ][:25]
            gaps.append(
                EvidenceGapItem(
                    gap_code="GAP-005",
                    rule_id="RULE-GAP-UNPROCESSED-FILES",
                    rule_version=cls.RULE_VERSION,
                    title="Inventoried Case Evidence Files Remain Unprocessed",
                    description=(
                        f"{completeness.unprocessed_files_count} structured file(s) lack "
                        f"completed parsing and {completeness.files_needing_ocr_count} "
                        "scanned/image file(s) have not completed local OCR."
                    ),
                    detection_reason="Inventoried supported files lack completed processing/OCR.",
                    severity=GuidancePriority.HIGH,
                    recommended_action=(
                        "Review unparsed files in Evidence Intake and explicitly confirm parsing "
                        "or local OCR extraction where relevant to the investigation."
                    ),
                    limitations="Some inventoried files may intentionally be auxiliary reference.",
                    source_references=deduplicate_source_refs(
                        [_ref_from_evidence_file(f, case_number) for f in unproc_files]
                    ),
                )
            )

        # GAP-006: Low-confidence or unreviewed OCR pages
        if completeness.ocr_low_confidence_pages > 0 or completeness.ocr_unreviewed_pages > 0:
            ocr_pages = (
                session.execute(
                    select(OcrPageResultModel)
                    .where(
                        OcrPageResultModel.case_id == case_id,
                        or_(
                            OcrPageResultModel.is_low_confidence.is_(True),
                            OcrPageResultModel.review_status.in_(
                                ["PENDING_REVIEW", "UNREVIEWED"]
                            ),
                        ),
                    )
                    .limit(25)
                )
                .scalars()
                .all()
            )
            ocr_refs = deduplicate_source_refs(
                [
                    build_source_ref(
                        record_id=p.id,
                        record_type="OCR",
                        case_id=case_id,
                        case_number=case_number,
                        evidence_file_id=p.evidence_file_id,
                        source_filename=p.source_filename,
                        source_relative_path=p.source_relative_path,
                        row_number=None,
                        page_number=p.page_number,
                        source_sha256=p.source_sha256,
                        processing_job_id=p.job_id,
                    )
                    for p in ocr_pages
                ]
            )
            gaps.append(
                EvidenceGapItem(
                    gap_code="GAP-006",
                    rule_id="RULE-GAP-OCR-REVIEW",
                    rule_version=cls.RULE_VERSION,
                    title="Low-Confidence or Unreviewed OCR Extracts Require IO Verification",
                    description=(
                        f"{completeness.ocr_low_confidence_pages} low-confidence page(s) and "
                        f"{completeness.ocr_unreviewed_pages} unreviewed OCR page(s) exist."
                    ),
                    detection_reason=(
                        "OcrPageResultModel.is_low_confidence == True or "
                        "review_status IN ('PENDING_REVIEW', 'UNREVIEWED')."
                    ),
                    severity=GuidancePriority.HIGH,
                    recommended_action=(
                        "Open OCR Review and compare 'PROCESSED EXTRACT (OCR)' text against the "
                        "scanned source page before relying on any extracted numbers/names."
                    ),
                    limitations=(
                        "OCR confidence scores indicate glyph legibility, not factual truth."
                    ),
                    source_references=ocr_refs,
                )
            )

        # GAP-007: Rejected rows or unconfirmed column mappings
        if completeness.rejected_records_count > 0 or completeness.unconfirmed_mappings_count > 0:
            rej_rows = (
                session.execute(
                    select(RejectedRecordModel)
                    .where(RejectedRecordModel.case_id == case_id)
                    .limit(20)
                )
                .scalars()
                .all()
            )
            map_rows = (
                session.execute(
                    select(ColumnMappingModel)
                    .where(ColumnMappingModel.case_id == case_id)
                    .limit(20)
                )
                .scalars()
                .all()
            )
            ambig_count = sum(
                1 for m in map_rows if (not m.is_confirmed) or json.loads(m.ambiguous_fields_json or "[]")  # noqa: E501
            )
            gaps.append(
                EvidenceGapItem(
                    gap_code="GAP-007",
                    rule_id="RULE-GAP-PARSE-ERRORS",
                    rule_version=cls.RULE_VERSION,
                    title="Rejected Parsed Rows or Ambiguous Column Mappings Unresolved",
                    description=(
                        f"{completeness.rejected_records_count} rejected row(s) and "
                        f"{ambig_count} unconfirmed/ambiguous column mapping(s) detected."
                    ),
                    detection_reason="RejectedRecordModel count > 0 or unconfirmed mapping.",
                    severity=GuidancePriority.HIGH,
                    recommended_action=(
                        "Inspect rejected source rows and confirm/correct ambiguous column "
                        "mappings in Evidence Parsing."
                    ),
                    limitations="Summary header rows or blank footers can also appear as rejected.",
                    source_references=deduplicate_source_refs(
                        [_ref_from_parsed(r, "REJECTED", case_id, case_number) for r in rej_rows]
                    ),
                )
            )

        return gaps
