"""Reusable provenance resolver & staleness fingerprinting for generated documents."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.analysis_models import AnalysisResultModel
from app.database.case_models import CaseHistoryEventModel, CaseModel
from app.database.evidence_models import EvidenceFileModel
from app.database.guidance_models import (
    DataQualityIssueModel,
    EvidenceGapModel,
    GuidanceRecommendationModel,
)
from app.database.legal_models import CaseLegalReferenceModel
from app.database.ocr_models import OcrPageResultModel
from app.database.parsing_models import (
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
    ProcessingJobModel,
)
from app.documents.escaping import sanitize_evidence_text


@dataclass(frozen=True)
class ResolvedCaseEvidence:
    """Verified, sanitized source snapshot for a single case plus staleness fingerprint."""

    case_id: str
    crime_number: str
    case_version: int
    source_fingerprint_sha256: str
    evidence_files: list[EvidenceFileModel]
    processing_jobs: list[ProcessingJobModel]
    cdr_samples: list[ParsedCdrRecordModel]
    ipdr_samples: list[ParsedIpdrRecordModel]
    caf_samples: list[ParsedCafRecordModel]
    bank_samples: list[ParsedBankTransactionModel]
    ocr_pages: list[OcrPageResultModel]
    analysis_results: list[AnalysisResultModel]
    gaps: list[EvidenceGapModel]
    dq_issues: list[DataQualityIssueModel]
    recommendations: list[GuidanceRecommendationModel]
    case_history: list[CaseHistoryEventModel]
    legal_references: list[CaseLegalReferenceModel]


class ReportProvenanceResolver:
    """Fetches exclusively case-scoped records & builds verifiable source citations."""

    @staticmethod
    def resolve(
        session: Session,
        case_row: CaseModel,
        *,
        selected_analysis_job_ids: list[str] | None = None,
        selected_legal_reference_ids: list[str] | None = None,
        selected_evidence_file_ids: list[str] | None = None,
    ) -> ResolvedCaseEvidence:
        cid = case_row.id

        ev_stmt = select(EvidenceFileModel).where(EvidenceFileModel.case_id == cid)
        if selected_evidence_file_ids:
            ev_stmt = ev_stmt.where(EvidenceFileModel.id.in_(selected_evidence_file_ids))
        ev_files = list(
            session.execute(ev_stmt.order_by(EvidenceFileModel.filename.asc()).limit(100))
            .scalars()
            .all()
        )

        pjobs = list(
            session.execute(
                select(ProcessingJobModel)
                .where(ProcessingJobModel.case_id == cid)
                .order_by(ProcessingJobModel.created_at.desc())
                .limit(25)
            )
            .scalars()
            .all()
        )

        cdr_samples = list(
            session.execute(
                select(ParsedCdrRecordModel)
                .where(
                    ParsedCdrRecordModel.case_id == cid,
                    ParsedCdrRecordModel.validation_outcome != "REJECTED",
                )
                .order_by(ParsedCdrRecordModel.source_row_number.asc())
                .limit(25)
            )
            .scalars()
            .all()
        )
        ipdr_samples = list(
            session.execute(
                select(ParsedIpdrRecordModel)
                .where(
                    ParsedIpdrRecordModel.case_id == cid,
                    ParsedIpdrRecordModel.validation_outcome != "REJECTED",
                )
                .limit(25)
            )
            .scalars()
            .all()
        )
        caf_samples = list(
            session.execute(
                select(ParsedCafRecordModel)
                .where(
                    ParsedCafRecordModel.case_id == cid,
                    ParsedCafRecordModel.validation_outcome != "REJECTED",
                )
                .limit(25)
            )
            .scalars()
            .all()
        )
        bank_samples = list(
            session.execute(
                select(ParsedBankTransactionModel)
                .where(
                    ParsedBankTransactionModel.case_id == cid,
                    ParsedBankTransactionModel.validation_outcome != "REJECTED",
                )
                .limit(25)
            )
            .scalars()
            .all()
        )

        ocr_pages = list(
            session.execute(
                select(OcrPageResultModel)
                .where(OcrPageResultModel.case_id == cid)
                .order_by(OcrPageResultModel.page_number.asc())
                .limit(25)
            )
            .scalars()
            .all()
        )

        an_stmt = select(AnalysisResultModel).where(AnalysisResultModel.case_id == cid)
        if selected_analysis_job_ids:
            an_stmt = an_stmt.where(AnalysisResultModel.job_id.in_(selected_analysis_job_ids))
        analysis_results = list(
            session.execute(an_stmt.order_by(AnalysisResultModel.executed_at.desc()).limit(50))
            .scalars()
            .all()
        )

        gaps = list(
            session.execute(select(EvidenceGapModel).where(EvidenceGapModel.case_id == cid))
            .scalars()
            .all()
        )
        dq_issues = list(
            session.execute(
                select(DataQualityIssueModel).where(DataQualityIssueModel.case_id == cid)
            )
            .scalars()
            .all()
        )
        recommendations = list(
            session.execute(
                select(GuidanceRecommendationModel).where(
                    GuidanceRecommendationModel.case_id == cid
                )
            )
            .scalars()
            .all()
        )
        history = list(
            session.execute(
                select(CaseHistoryEventModel)
                .where(CaseHistoryEventModel.case_id == cid)
                .order_by(CaseHistoryEventModel.occurred_at.asc())
                .limit(50)
            )
            .scalars()
            .all()
        )

        lg_stmt = select(CaseLegalReferenceModel).where(CaseLegalReferenceModel.case_id == cid)
        if selected_legal_reference_ids:
            lg_stmt = lg_stmt.where(
                CaseLegalReferenceModel.id.in_(selected_legal_reference_ids)
            )
        legal_refs = list(
            session.execute(lg_stmt.order_by(CaseLegalReferenceModel.created_at.desc()).limit(25))
            .scalars()
            .all()
        )

        fingerprint_obj: dict[str, Any] = {
            "case_version": case_row.version,
            "case_status": case_row.status,
            "evidence": [(e.id, e.baseline_sha256, e.integrity_status) for e in ev_files],
            "ocr": [(o.id, o.review_status, o.confidence_score) for o in ocr_pages],
            "analysis": [(a.id, a.job_id) for a in analysis_results],
            "recs": [(r.id, r.status, r.priority) for r in recommendations],
            "legal": [(lr.id, lr.provision_version_id) for lr in legal_refs],
        }
        fp = hashlib.sha256(
            json.dumps(fingerprint_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()

        return ResolvedCaseEvidence(
            case_id=cid,
            crime_number=case_row.crime_number,
            case_version=case_row.version,
            source_fingerprint_sha256=fp,
            evidence_files=ev_files,
            processing_jobs=pjobs,
            cdr_samples=cdr_samples,
            ipdr_samples=ipdr_samples,
            caf_samples=caf_samples,
            bank_samples=bank_samples,
            ocr_pages=ocr_pages,
            analysis_results=analysis_results,
            gaps=gaps,
            dq_issues=dq_issues,
            recommendations=recommendations,
            case_history=history,
            legal_references=legal_refs,
        )

    @staticmethod
    def format_parsed_citation(row: object, rec_type: str) -> str:
        """Build exact file + worksheet/row/page + hash citation string."""
        fname = sanitize_evidence_text(getattr(row, "source_filename", None) or "(unknown)")
        row_no = getattr(row, "source_row_number", None)
        page_no = getattr(row, "source_page_number", None)
        sha = (getattr(row, "source_sha256", None) or "")[:12]
        extra_raw = getattr(row, "extra_fields_json", None)
        sheet = None
        if extra_raw:
            try:
                sheet = json.loads(extra_raw).get("_worksheet")
            except ValueError:
                sheet = None
        loc_parts = [fname]
        if sheet:
            loc_parts.append(f"sheet '{sanitize_evidence_text(str(sheet), max_len=64)}'")
        if row_no is not None:
            loc_parts.append(f"row {row_no}")
        if page_no is not None:
            loc_parts.append(f"page {page_no}")
        return f"[{rec_type}] {', '.join(loc_parts)} (sha256:{sha}...)"
