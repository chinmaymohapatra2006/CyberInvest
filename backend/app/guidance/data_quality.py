"""Data-quality & cross-record contradiction detection preserving conflicting sources."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.contracts import normalize_phone_identifier
from app.analysis.provenance import build_source_ref
from app.database.evidence_models import EvidenceFileModel
from app.database.ocr_models import OcrPageResultModel
from app.database.parsing_models import (
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    RejectedRecordModel,
)
from app.guidance.contracts import DataQualityItem, GuidancePriority


def _source_dict(row: object, rec_type: str, case_id: str, case_number: str, summary: str) -> dict:
    ref = build_source_ref(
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
    ).to_dict()
    ref["observed_summary"] = summary
    return ref


class DataQualityService:
    """Identifies inconsistencies, duplicates, missing fields, & OCR/integrity warnings."""

    @staticmethod
    def assess(session: Session, case_id: str, case_number: str) -> list[DataQualityItem]:
        issues: list[DataQualityItem] = []

        # 1. Conflicting subscriber names for the same mobile number in CAF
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
        by_phone: dict[str, list[ParsedCafRecordModel]] = defaultdict(list)
        for caf in cafs:
            norm = normalize_phone_identifier(caf.mobile_number_norm or caf.mobile_number_raw)
            if norm:
                by_phone[norm].append(caf)

        for phone, rows in sorted(by_phone.items()):
            distinct_names = {
                (r.subscriber_name or "").strip().lower()
                for r in rows
                if r.subscriber_name and r.subscriber_name.strip()
            }
            if len(distinct_names) > 1:
                issues.append(
                    DataQualityItem(
                        issue_key=f"dq_caf_name_conflict_{phone}",
                        issue_type="CONFLICTING_SUBSCRIBER_INFO",
                        severity=GuidancePriority.HIGH,
                        title=f"Conflicting CAF Subscriber Names for {phone}",
                        description=(
                            f"Multiple CAF records for {phone} report differing subscriber names. "
                            "Both source records are preserved untouched for verification."
                        ),
                        conflicting_sources=[
                            _source_dict(
                                r,
                                "CAF",
                                case_id,
                                case_number,
                                f"subscriber_name={r.subscriber_name!r}, "
                                f"activation={r.activation_date_norm}",
                            )
                            for r in rows[:10]
                        ],
                        limitations=(
                            "Re-issued prepaid SIMs or OCR/typo differences across activation "
                            "dates can cause distinct historical subscriber names."
                        ),
                    )
                )

        # 2. CAF activation IMEI inconsistent with CDR IMEIs
        cdrs = (
            session.execute(
                select(ParsedCdrRecordModel)
                .where(
                    ParsedCdrRecordModel.case_id == case_id,
                    ParsedCdrRecordModel.validation_outcome != "REJECTED",
                )
                .limit(2000)
            )
            .scalars()
            .all()
        )
        cdr_imeis_by_phone: dict[str, list[ParsedCdrRecordModel]] = defaultdict(list)
        dup_buckets: dict[tuple[str | None, str | None, str, int | None], list[ParsedCdrRecordModel]] = defaultdict(list)  # noqa: E501

        for c in cdrs:
            caller = normalize_phone_identifier(c.calling_number_norm or c.calling_number_raw)
            if caller and c.imei and c.imei.strip():
                cdr_imeis_by_phone[caller].append(c)
            ts_str = c.call_timestamp_utc.isoformat() if c.call_timestamp_utc else ""
            if caller and ts_str:
                dup_buckets[(caller, c.called_number_norm, ts_str, c.duration_seconds)].append(c)

        for phone, caf_rows in sorted(by_phone.items()):
            cdr_rows = cdr_imeis_by_phone.get(phone, [])
            cdr_imei_set = {r.imei.strip() for r in cdr_rows if r.imei}
            for caf in caf_rows:
                if caf.imei_at_activation and cdr_imei_set:
                    act_imei = caf.imei_at_activation.strip()
                    if act_imei not in cdr_imei_set:
                        sources = [
                            _source_dict(
                                caf,
                                "CAF",
                                case_id,
                                case_number,
                                f"imei_at_activation={act_imei}",
                            ),
                            *[
                                _source_dict(
                                    r, "CDR", case_id, case_number, f"cdr_imei={r.imei}"
                                )
                                for r in cdr_rows[:4]
                            ],
                        ]
                        issues.append(
                            DataQualityItem(
                                issue_key=f"dq_imei_mismatch_{phone}",
                                issue_type="INCONSISTENT_IMEI_VALUES",
                                severity=GuidancePriority.MEDIUM,
                                title=f"CAF Activation IMEI Differs From CDR IMEI ({phone})",
                                description=(
                                    f"CAF activation IMEI '{act_imei}' differs from CDR IMEI(s) "
                                    f"{sorted(cdr_imei_set)} for {phone}."
                                ),
                                conflicting_sources=sources,
                                limitations=(
                                    "Subscribers frequently change physical handsets after SIM "
                                    "activation; confirm activation dates and handover history."
                                ),
                            )
                        )
                        break

        # 3. Duplicate-looking CDR rows
        dup_examples = [rows for rows in dup_buckets.values() if len(rows) > 1]
        if dup_examples:
            flat_sources = [
                _source_dict(
                    r,
                    "CDR",
                    case_id,
                    case_number,
                    f"call={r.calling_number_norm}->{r.called_number_norm}@{r.call_timestamp_utc}",
                )
                for group in dup_examples[:5]
                for r in group[:2]
            ]
            issues.append(
                DataQualityItem(
                    issue_key="dq_cdr_duplicate_like_records",
                    issue_type="DUPLICATE_LOOKING_RECORDS",
                    severity=GuidancePriority.LOW,
                    title=f"Duplicate-Looking CDR Groups Detected ({len(dup_examples)})",
                    description=(
                        f"Found {len(dup_examples)} group(s) of CDR rows with identical caller, "
                        "callee, timestamp, and duration."
                    ),
                    conflicting_sources=flat_sources,
                    limitations=(
                        "Overlapping multi-tower CDR extractions or re-imported overlapping "
                        "date files can create identical rows without altered evidence."
                    ),
                )
            )

        # 4. Ambiguous Bank DR/CR rows or missing UTR/date references
        banks = (
            session.execute(
                select(ParsedBankTransactionModel)
                .where(
                    ParsedBankTransactionModel.case_id == case_id,
                    ParsedBankTransactionModel.validation_outcome != "REJECTED",
                )
                .limit(500)
            )
            .scalars()
            .all()
        )
        ambig_banks = [b for b in banks if b.dr_cr_ambiguous]
        if ambig_banks:
            issues.append(
                DataQualityItem(
                    issue_key="dq_bank_ambiguous_drcr",
                    issue_type="AMBIGUOUS_BANK_DIRECTION",
                    severity=GuidancePriority.HIGH,
                    title=f"Ambiguous Bank Debit/Credit Entries ({len(ambig_banks)})",
                    description=(
                        f"{len(ambig_banks)} bank transaction row(s) had ambiguous DR/CR direction "
                        "during deterministic parsing."
                    ),
                    conflicting_sources=[
                        _source_dict(
                            b,
                            "BANK",
                            case_id,
                            case_number,
                            f"date={b.txn_date_norm}, debit={b.debit_amount}, "
                            f"credit={b.credit_amount}",
                        )
                        for b in ambig_banks[:10]
                    ],
                    limitations=(
                        "Verify against the original bank PDF/CSV statement before tallying."
                    ),
                )
            )

        # 5. Rejected source rows & unreviewed OCR extracts & file integrity warnings
        rej_rows = (
            session.execute(
                select(RejectedRecordModel)
                .where(RejectedRecordModel.case_id == case_id)
                .limit(10)
            )
            .scalars()
            .all()
        )
        if rej_rows:
            issues.append(
                DataQualityItem(
                    issue_key="dq_rejected_parse_rows",
                    issue_type="UNRESOLVED_VALIDATION_ERRORS",
                    severity=GuidancePriority.HIGH,
                    title="Rejected Source Rows Excluded From Calculations",
                    description=(
                        "Some rows failed schema/date/IP/amount validation during ingest and are "
                        "excluded from deterministic calculations."
                    ),
                    conflicting_sources=[
                        _source_dict(
                            r,
                            "REJECTED",
                            case_id,
                            case_number,
                            f"rule={r.validation_rule}, reason={r.reason}",
                        )
                        for r in rej_rows
                    ],
                    limitations=(
                        "Inspect raw preview against original files to rule out bad mappings."
                    ),
                )
            )

        unrev_ocr = (
            session.execute(
                select(OcrPageResultModel)
                .where(
                    OcrPageResultModel.case_id == case_id,
                    OcrPageResultModel.review_status.in_(["PENDING_REVIEW", "UNREVIEWED"]),
                )
                .limit(10)
            )
            .scalars()
            .all()
        )
        if unrev_ocr:
            issues.append(
                DataQualityItem(
                    issue_key="dq_unreviewed_ocr_extracts",
                    issue_type="UNREVIEWED_OCR_RESULTS",
                    severity=GuidancePriority.HIGH,
                    title=f"Unreviewed OCR Extracts ({len(unrev_ocr)}+ page(s))",
                    description=(
                        "OCR extracts remain unreviewed and must not be relied upon as verified "
                        "evidence until IO acceptance."
                    ),
                    conflicting_sources=[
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
                        ).to_dict()
                        | {"observed_summary": f"confidence={p.confidence_score}, status={p.review_status}"}  # noqa: E501
                        for p in unrev_ocr
                    ],
                    limitations="Automated OCR output can misread degraded scans and digits.",
                )
            )

        changed_files = (
            session.execute(
                select(EvidenceFileModel)
                .where(
                    EvidenceFileModel.case_id == case_id,
                    EvidenceFileModel.integrity_status.in_(
                        ["CHANGED", "MISSING", "UNREADABLE", "VERIFICATION_ERROR"]
                    ),
                )
                .limit(10)
            )
            .scalars()
            .all()
        )
        if changed_files:
            issues.append(
                DataQualityItem(
                    issue_key="dq_evidence_integrity_warnings",
                    issue_type="INTEGRITY_WARNINGS",
                    severity=GuidancePriority.CRITICAL,
                    title=f"Evidence File Integrity Warnings ({len(changed_files)})",
                    description=(
                        "One or more original evidence files no longer match baseline SHA-256."
                    ),
                    conflicting_sources=[
                        build_source_ref(
                            record_id=f.id,
                            record_type="FILE",
                            case_id=case_id,
                            case_number=case_number,
                            evidence_file_id=f.id,
                            source_filename=f.filename,
                            source_relative_path=f.relative_path,
                            row_number=1,
                            page_number=None,
                            source_sha256=f.baseline_sha256 or ("0" * 64),
                            processing_job_id=f.last_seen_scan_id,
                        ).to_dict()
                        | {
                            "observed_summary": (
                                f"integrity_status={f.integrity_status}, "
                                f"latest_sha256={f.latest_sha256}"
                            )
                        }
                        for f in changed_files
                    ],
                    limitations="Do not re-parse changed files without verifying forensic media.",
                )
            )

        return issues
