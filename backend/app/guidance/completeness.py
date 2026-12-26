"""Deterministic case-data completeness assessment without misleading percentage scores."""

from __future__ import annotations

import json

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.analysis_models import AnalysisJobModel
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
from app.guidance.contracts import CaseCompletenessReport


class CaseCompletenessAssessor:
    """Evaluates evidence availability, processing state, OCR reviews, & integrity."""

    @staticmethod
    def assess(session: Session, case_id: str) -> CaseCompletenessReport:
        files = (
            session.execute(
                select(EvidenceFileModel).where(EvidenceFileModel.case_id == case_id)
            )
            .scalars()
            .all()
        )
        completed_parse_ids = set(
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
        ocr_done_file_ids = set(
            session.execute(
                select(OcrPageResultModel.evidence_file_id).where(
                    OcrPageResultModel.case_id == case_id,
                    OcrPageResultModel.processing_status == "COMPLETED",
                )
            )
            .scalars()
            .all()
        )

        unprocessed_count = 0
        needs_ocr_count = 0
        integrity_warn_count = 0
        for ev in files:
            if ev.integrity_status in {"CHANGED", "MISSING", "UNREADABLE", "VERIFICATION_ERROR"}:
                integrity_warn_count += 1
            is_ocr_candidate = (
                ev.detected_category == "IMAGE"
                or (
                    ev.detected_category == "PDF"
                    and ev.pdf_text_capability in {"LIKELY_SCANNED", "NEEDS_OCR", "UNKNOWN"}
                )
            )
            if is_ocr_candidate and ev.id not in ocr_done_file_ids:
                needs_ocr_count += 1
            elif (
                ev.detected_category in {"CSV", "XLSX", "XLS", "TEXT", "PDF"}
                and ev.id not in completed_parse_ids
                and ev.id not in ocr_done_file_ids
            ):
                unprocessed_count += 1

        cdr_count = _scalar_count(session, ParsedCdrRecordModel, case_id, accepted_only=True)
        ipdr_count = _scalar_count(session, ParsedIpdrRecordModel, case_id, accepted_only=True)
        caf_count = _scalar_count(session, ParsedCafRecordModel, case_id, accepted_only=True)
        bank_count = _scalar_count(
            session, ParsedBankTransactionModel, case_id, accepted_only=True
        )
        rejected_count = int(
            session.execute(
                select(func.count())
                .select_from(RejectedRecordModel)
                .where(RejectedRecordModel.case_id == case_id)
            ).scalar_one()
            or 0
        )

        mappings = (
            session.execute(
                select(ColumnMappingModel).where(ColumnMappingModel.case_id == case_id)
            )
            .scalars()
            .all()
        )
        unconfirmed_mappings = sum(
            1
            for m in mappings
            if (not m.is_confirmed) or bool(json.loads(m.ambiguous_fields_json or "[]"))
        )

        ocr_pages = (
            session.execute(
                select(OcrPageResultModel).where(OcrPageResultModel.case_id == case_id)
            )
            .scalars()
            .all()
        )
        ocr_low = sum(1 for p in ocr_pages if p.is_low_confidence)
        ocr_unrev = sum(
            1 for p in ocr_pages if p.review_status in {"PENDING_REVIEW", "UNREVIEWED"}
        )

        completed_analysis = int(
            session.execute(
                select(func.count())
                .select_from(AnalysisJobModel)
                .where(
                    AnalysisJobModel.case_id == case_id,
                    AnalysisJobModel.status.in_(["COMPLETED", "COMPLETED_WITH_WARNINGS"]),
                )
            ).scalar_one()
            or 0
        )

        available: list[str] = []
        missing: list[str] = []
        category_counts = (
            ("CDR", cdr_count),
            ("IPDR", ipdr_count),
            ("CAF", caf_count),
            ("BANK", bank_count),
            ("SCANNED_OCR", len(ocr_pages)),
        )
        for label, cnt in category_counts:
            if cnt > 0:
                available.append(label)
            else:
                missing.append(label)

        warnings: list[str] = []
        if integrity_warn_count:
            warnings.append(
                f"{integrity_warn_count} evidence file(s) show baseline integrity changes/errors."
            )
        if unprocessed_count:
            warnings.append(f"{unprocessed_count} inventoried file(s) await deterministic parsing.")
        if needs_ocr_count:
            warnings.append(f"{needs_ocr_count} scanned/image file(s) have not run local OCR.")
        if ocr_low:
            warnings.append(f"{ocr_low} OCR page(s) fell below configured confidence threshold.")
        if ocr_unrev:
            warnings.append(f"{ocr_unrev} OCR page(s) remain unreviewed by the officer.")
        if rejected_count:
            warnings.append(f"{rejected_count} parsed row(s) were rejected during ingest.")
        if unconfirmed_mappings:
            warnings.append(
                f"{unconfirmed_mappings} column mapping(s) are unconfirmed or ambiguous."
            )

        criteria = [
            "Checked inventoried evidence_files against completed parsing and OCR job summaries.",
            "Checked SHA-256 baseline integrity status across all case evidence_files.",
            "Counted accepted/flagged parsed rows in CDR, IPDR, CAF, and BANK tables.",
            "Counted rejected source rows and unconfirmed/ambiguous column mappings.",
            "Audited OCR page-level confidence flags and IO review statuses.",
            "Did not compute a universal completeness percentage because investigation needs vary.",
        ]

        return CaseCompletenessReport(
            case_id=case_id,
            available_categories=available,
            missing_categories=missing,
            total_inventoried_files=len(files),
            unprocessed_files_count=unprocessed_count,
            files_needing_ocr_count=needs_ocr_count,
            integrity_warnings_count=integrity_warn_count,
            cdr_count=cdr_count,
            ipdr_count=ipdr_count,
            caf_count=caf_count,
            bank_count=bank_count,
            rejected_records_count=rejected_count,
            unconfirmed_mappings_count=unconfirmed_mappings,
            ocr_total_pages=len(ocr_pages),
            ocr_low_confidence_pages=ocr_low,
            ocr_unreviewed_pages=ocr_unrev,
            completed_analysis_jobs=completed_analysis,
            data_quality_warnings=warnings,
            assessment_criteria=criteria,
            limitations=(
                "Not every cybercrime investigation requires every evidence category (for example, "
                "financial fraud cases may not involve IPDR logs). Missing categories indicate "
                "only that no accepted records currently exist in case storage."
            ),
        )


def _scalar_count(session: Session, model: type, case_id: str, *, accepted_only: bool) -> int:
    stmt = select(func.count()).select_from(model).where(model.case_id == case_id)
    if accepted_only:
        stmt = stmt.where(model.validation_outcome != "REJECTED")
    return int(session.execute(stmt).scalar_one() or 0)
