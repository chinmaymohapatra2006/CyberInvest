"""Initial approved deterministic investigation tools built over Prompts 4-7 services.

No SQL execution, shell commands, arbitrary filesystem access, network calls,
cross-case correlation, suspect scoring, or report generation exists here.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent.citations import EvidenceCitation, EvidenceCitationService
from app.agent.context import AgentExecutionContext
from app.agent.registry import (
    ControlledToolRegistry,
    RegisteredToolSpec,
    ToolExecutionError,
    ToolHandlerOutput,
)
from app.analysis import AnalysisJobManager
from app.database.case_models import CaseModel
from app.database.evidence_models import EvidenceFileModel
from app.database.ocr_models import OcrPageResultModel
from app.database.parsing_models import (
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
    RejectedRecordModel,
)
from app.evidence.repository import EvidenceFilterParams, EvidenceRepository
from app.guidance import GuidanceService
from app.legal import LegalReferenceService
from app.ocr.repository import OcrRepository
from app.parsing.repository import ParsedRecordRepository
from app.schemas.analysis import AnalysisParametersInput
from app.security import Permission


class EmptyToolInput(BaseModel):
    """Parameterless case-scoped tool input."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class CaseSummaryOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    crime_number: str
    incident_date: str
    police_station: str
    district: str
    status: str
    description: str


def _handle_case_summary(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    row = session.execute(select(CaseModel).where(CaseModel.id == ctx.case_id)).scalar_one_or_none()
    if row is None:
        raise ToolExecutionError("CASE_NOT_FOUND", "Authorized case was not found.")
    data = {
        "case_id": row.id,
        "crime_number": row.crime_number,
        "incident_date": row.incident_date.isoformat(),
        "police_station": row.police_station,
        "district": row.district,
        "status": row.status,
        "description": row.description,
    }
    return ToolHandlerOutput(
        summary_text=(
            f"Case {row.crime_number} ({row.status}) at {row.police_station}, "
            f"{row.district}; incident date {row.incident_date.isoformat()}."
        ),
        structured_data=data,
        citations=[],
        warnings=[],
    )


class ListEvidenceInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    limit: int = Field(default=20, ge=1, le=50)


class ListEvidenceOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_files: int
    selected_count: int
    changed_count: int
    files: list[dict[str, Any]]


def _handle_list_evidence(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    typed = ListEvidenceInput.model_validate(params)
    res = EvidenceRepository().list_files(
        session,
        case_id=ctx.case_id,
        filters=EvidenceFilterParams(page=1, page_size=typed.limit),
    )
    items_out: list[dict[str, Any]] = []
    citations: list[EvidenceCitation] = []
    for idx, f in enumerate(res.items, start=1):
        items_out.append(
            {
                "evidence_file_id": f.id,
                "filename": f.filename,
                "detected_category": f.detected_category.value,
                "classification": f.classification.value,
                "integrity_status": f.integrity_status.value,
                "is_selected": f.is_selected,
            }
        )
        citations.append(
            EvidenceCitationService.build_citation(
                citation_id=f"ev-{idx}",
                case_number=ctx.crime_number,
                evidence_filename=f.filename,
                evidence_file_id=f.id,
                relative_path=f.relative_path,
                source_sha256=f.baseline_sha256,
            )
        )
    return ToolHandlerOutput(
        summary_text=(
            f"Inventoried {res.total} file(s) in case {ctx.crime_number} "
            f"({res.selected_count} selected, {res.changed_count} flagged)."
        ),
        structured_data={
            "total_files": res.total,
            "selected_count": res.selected_count,
            "changed_count": res.changed_count,
            "files": items_out,
        },
        citations=citations,
        warnings=[],
    )


class EvidenceMetadataInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_id: str = Field(..., min_length=1, max_length=64)


class EvidenceMetadataOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_file_id: str
    filename: str
    detected_category: str
    classification: str
    integrity_status: str
    baseline_sha256: str | None
    size_bytes: int
    observation_count: int


def _handle_evidence_metadata(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    typed = EvidenceMetadataInput.model_validate(params)
    detail = EvidenceRepository().get_file_detail(
        session, case_id=ctx.case_id, file_id=typed.evidence_file_id
    )
    if detail is None:
        raise ToolExecutionError(
            "EVIDENCE_FILE_NOT_FOUND",
            "Requested evidence file was not found in the active authorized case.",
        )
    f = detail.file
    cit = EvidenceCitationService.build_citation(
        citation_id="ev-meta-1",
        case_number=ctx.crime_number,
        evidence_filename=f.filename,
        evidence_file_id=f.id,
        relative_path=f.relative_path,
        source_sha256=f.baseline_sha256,
    )
    return ToolHandlerOutput(
        summary_text=(
            f"File '{f.filename}' ({f.detected_category.value}/{f.classification.value}), "
            f"integrity={f.integrity_status.value}, size={f.size_bytes} bytes."
        ),
        structured_data={
            "evidence_file_id": f.id,
            "filename": f.filename,
            "detected_category": f.detected_category.value,
            "classification": f.classification.value,
            "integrity_status": f.integrity_status.value,
            "baseline_sha256": f.baseline_sha256,
            "size_bytes": f.size_bytes,
            "observation_count": len(detail.observations),
        },
        citations=[cit],
        warnings=[],
    )


class ProcessingJobsOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_jobs: int
    jobs: list[dict[str, Any]]


def _handle_processing_jobs(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    jobs = ParsedRecordRepository().list_jobs(session, case_id=ctx.case_id, limit=15)
    jobs_out = [
        {
            "job_id": j.id,
            "status": j.status,
            "total_files": j.total_files,
            "processed_files": j.processed_files,
            "total_rows_read": j.total_rows_read,
            "accepted_rows": j.accepted_rows,
            "rejected_rows": j.rejected_rows,
            "needs_review_rows": j.needs_review_rows,
        }
        for j in jobs
    ]
    return ToolHandlerOutput(
        summary_text=f"Found {len(jobs)} evidence processing job(s) in case {ctx.crime_number}.",
        structured_data={"total_jobs": len(jobs), "jobs": jobs_out},
        citations=[],
        warnings=[],
    )


class ParsedCountsOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    cdr_count: int
    ipdr_count: int
    caf_count: int
    bank_count: int
    rejected_count: int


def _handle_parsed_counts(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    cdr = int(
        session.execute(
            select(func.count(ParsedCdrRecordModel.id)).where(
                ParsedCdrRecordModel.case_id == ctx.case_id
            )
        ).scalar_one()
    )
    ipdr = int(
        session.execute(
            select(func.count(ParsedIpdrRecordModel.id)).where(
                ParsedIpdrRecordModel.case_id == ctx.case_id
            )
        ).scalar_one()
    )
    caf = int(
        session.execute(
            select(func.count(ParsedCafRecordModel.id)).where(
                ParsedCafRecordModel.case_id == ctx.case_id
            )
        ).scalar_one()
    )
    bank = int(
        session.execute(
            select(func.count(ParsedBankTransactionModel.id)).where(
                ParsedBankTransactionModel.case_id == ctx.case_id
            )
        ).scalar_one()
    )
    rej = int(
        session.execute(
            select(func.count(RejectedRecordModel.id)).where(
                RejectedRecordModel.case_id == ctx.case_id
            )
        ).scalar_one()
    )

    # Attach sample verified source file citations contributing to extracted counts.
    src_files = (
        session.execute(
            select(EvidenceFileModel)
            .where(EvidenceFileModel.case_id == ctx.case_id)
            .limit(10)
        )
        .scalars()
        .all()
    )
    cits = [
        EvidenceCitationService.build_citation(
            citation_id=f"parse-src-{i}",
            case_number=ctx.crime_number,
            evidence_filename=f.filename,
            evidence_file_id=f.id,
            relative_path=f.relative_path,
            source_sha256=f.baseline_sha256,
        )
        for i, f in enumerate(src_files, start=1)
    ]

    return ToolHandlerOutput(
        summary_text=(
            f"Parsed records for {ctx.crime_number}: "
            f"CDR={cdr}, IPDR={ipdr}, CAF={caf}, BANK={bank}, Rejected={rej}."
        ),
        structured_data={
            "cdr_count": cdr,
            "ipdr_count": ipdr,
            "caf_count": caf,
            "bank_count": bank,
            "rejected_count": rej,
        },
        citations=cits,
        warnings=[],
    )


class OcrStatusOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    total_ocr_jobs: int
    total_pages: int
    low_confidence_pages: int
    accepted_pages: int
    jobs: list[dict[str, Any]]


def _handle_ocr_status(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    repo = OcrRepository()
    jobs = repo.list_jobs(session, case_id=ctx.case_id, limit=15)
    total_pages = int(
        session.execute(
            select(func.count(OcrPageResultModel.id)).where(
                OcrPageResultModel.case_id == ctx.case_id
            )
        ).scalar_one()
    )
    low_conf = int(
        session.execute(
            select(func.count(OcrPageResultModel.id)).where(
                OcrPageResultModel.case_id == ctx.case_id,
                OcrPageResultModel.is_low_confidence.is_(True),
            )
        ).scalar_one()
    )
    accepted = int(
        session.execute(
            select(func.count(OcrPageResultModel.id)).where(
                OcrPageResultModel.case_id == ctx.case_id,
                OcrPageResultModel.review_status == "ACCEPTED",
            )
        ).scalar_one()
    )
    sample_pages = repo.list_pages(session, case_id=ctx.case_id, page=1, page_size=10).items
    cits = [
        EvidenceCitationService.build_citation(
            citation_id=f"ocr-pg-{i}",
            case_number=ctx.crime_number,
            evidence_filename=pg.source_filename,
            evidence_file_id=pg.evidence_file_id,
            relative_path=pg.source_relative_path,
            page_number=pg.page_number,
            processing_job_id=pg.job_id,
            source_sha256=pg.source_sha256,
            is_ocr=True,
            ocr_output_label=pg.output_label,
            ocr_confidence_score=pg.confidence_score,
            ocr_review_status=pg.review_status,
        )
        for i, pg in enumerate(sample_pages, start=1)
    ]
    return ToolHandlerOutput(
        summary_text=(
            f"OCR status for {ctx.crime_number}: {len(jobs)} job(s), "
            f"{total_pages} page(s), {low_conf} low-confidence, {accepted} IO-accepted."
        ),
        structured_data={
            "total_ocr_jobs": len(jobs),
            "total_pages": total_pages,
            "low_confidence_pages": low_conf,
            "accepted_pages": accepted,
            "jobs": [
                {
                    "job_id": j.id,
                    "status": j.status,
                    "languages": j.requested_languages,
                    "processed_pages": j.processed_pages,
                    "low_confidence_pages": j.low_confidence_pages,
                }
                for j in jobs
            ],
        },
        citations=cits,
        warnings=[],
    )


class CitationsListOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verified_evidence_count: int
    verified_ocr_extract_count: int


def _handle_evidence_citations(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    ev_list = EvidenceRepository().list_files(
        session, case_id=ctx.case_id, filters=EvidenceFilterParams(page=1, page_size=25)
    )
    ocr_extracts = OcrRepository().list_verified_extracts(session, case_id=ctx.case_id)
    cits: list[EvidenceCitation] = []
    for idx, f in enumerate(ev_list.items, start=1):
        cits.append(
            EvidenceCitationService.build_citation(
                citation_id=f"ref-ev-{idx}",
                case_number=ctx.crime_number,
                evidence_filename=f.filename,
                evidence_file_id=f.id,
                relative_path=f.relative_path,
                source_sha256=f.baseline_sha256,
            )
        )
    for idx, ext in enumerate(ocr_extracts[:25], start=1):
        cits.append(
            EvidenceCitationService.build_citation(
                citation_id=f"ref-ocr-{idx}",
                case_number=ctx.crime_number,
                evidence_filename=ext.source_filename,
                evidence_file_id=ext.evidence_file_id,
                relative_path=ext.source_relative_path,
                page_number=ext.page_number,
                processing_job_id=ext.job_id,
                source_sha256=ext.source_sha256,
                is_ocr=True,
                ocr_output_label=ext.output_label,
                ocr_confidence_score=ext.confidence_score,
                ocr_review_status=ext.review_status,
            )
        )
    return ToolHandlerOutput(
        summary_text=(
            f"Retrieved {len(ev_list.items)} evidence file reference(s) and "
            f"{len(ocr_extracts)} verified OCR extract reference(s) for {ctx.crime_number}."
        ),
        structured_data={
            "verified_evidence_count": len(ev_list.items),
            "verified_ocr_extract_count": len(ocr_extracts),
        },
        citations=cits,
        warnings=[],
    )


class TargetNumberToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_number: str = Field(min_length=3, max_length=32)
    top_n: int = Field(default=15, ge=1, le=50)


class OptionalPhoneAnalysisInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_number: str | None = Field(default=None, max_length=32)
    ranking_by: str = Field(default="call_count")
    top_n: int = Field(default=25, ge=1, le=50)


class TimeActivityToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_number: str | None = Field(default=None, max_length=32)
    night_start_hour: int = Field(default=22, ge=0, le=23)
    night_end_hour: int = Field(default=5, ge=0, le=23)
    gap_hours_threshold: int = Field(default=24, ge=1, le=720)


class BankAnalysisToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    account_reference: str | None = Field(default=None, max_length=128)
    top_n: int = Field(default=20, ge=1, le=50)


class CdrBankCorrelationToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_number: str | None = Field(default=None, max_length=32)
    account_reference: str | None = Field(default=None, max_length=128)
    window_minutes: int = Field(default=30, ge=1, le=1440)


class CrossCaseToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_identifier: str | None = Field(default=None, max_length=128)


class AnalysisToolOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: str
    analysis_type: str
    status: str
    total_input_records: int
    findings: list[dict[str, Any]]


def _run_analysis_tool(
    session: Session,
    ctx: AgentExecutionContext,
    *,
    analysis_type: str,
    params: AnalysisParametersInput,
) -> ToolHandlerOutput:
    mgr = AnalysisJobManager()
    detail = mgr.create_and_run_job(session, ctx.actor, ctx.case_id, analysis_type, params)

    citations: list[EvidenceCitation] = []
    findings_summary: list[dict[str, Any]] = []
    warnings: list[str] = []

    for idx, finding in enumerate(detail.findings):
        findings_summary.append(
            {
                "result_key": finding.result_key,
                "finding_category": finding.finding_category,
                "title": finding.title,
                "description": finding.description,
                "limitations": finding.limitations,
                "result_payload": finding.result_payload,
            }
        )
        if finding.data_quality_note:
            warnings.append(finding.data_quality_note)
        for r_idx, ref in enumerate(finding.source_references[:15]):
            citations.append(
                EvidenceCitationService.build_citation(
                    citation_id=f"{detail.job.id}-{idx}-{r_idx}",
                    case_number=ref.case_number or ctx.crime_number,
                    evidence_filename=ref.source_filename,
                    evidence_file_id=ref.evidence_file_id,
                    relative_path=ref.source_relative_path,
                    row_number=ref.row_number,
                    page_number=ref.page_number,
                    processing_job_id=ref.processing_job_id,
                    source_sha256=ref.source_sha256,
                )
            )

    summary = detail.job.summary_message or f"Completed {analysis_type} analysis."
    return ToolHandlerOutput(
        summary_text=summary,
        structured_data={
            "job_id": detail.job.id,
            "analysis_type": detail.job.analysis_type,
            "status": detail.job.status,
            "total_input_records": detail.job.total_input_records,
            "findings": findings_summary,
        },
        citations=citations[:40],
        warnings=warnings,
    )


def _handle_number_profile_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, TargetNumberToolInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="NUMBER_PROFILE",
        params=AnalysisParametersInput(target_number=params.target_number, top_n=params.top_n),
    )


def _handle_contact_frequency_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, OptionalPhoneAnalysisInput)
    rank = params.ranking_by if params.ranking_by in {"call_count", "duration_seconds"} else "call_count"  # noqa: E501
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="CONTACT_FREQUENCY",
        params=AnalysisParametersInput(
            target_number=params.target_number,
            ranking_by=rank,  # type: ignore[arg-type]
            top_n=params.top_n,
        ),
    )


def _handle_time_activity_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, TimeActivityToolInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="TIME_ACTIVITY",
        params=AnalysisParametersInput(
            target_number=params.target_number,
            night_start_hour=params.night_start_hour,
            night_end_hour=params.night_end_hour,
            gap_hours_threshold=params.gap_hours_threshold,
        ),
    )


def _handle_imei_imsi_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, OptionalPhoneAnalysisInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="IMEI_IMSI",
        params=AnalysisParametersInput(target_number=params.target_number),
    )


def _handle_ipdr_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, EmptyToolInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="IPDR_ANALYSIS",
        params=AnalysisParametersInput(),
    )


def _handle_bank_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, BankAnalysisToolInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="BANK_ANALYSIS",
        params=AnalysisParametersInput(
            account_reference=params.account_reference,
            top_n=params.top_n,
        ),
    )


def _handle_cdr_bank_corr_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, CdrBankCorrelationToolInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="CDR_BANK_CORRELATION",
        params=AnalysisParametersInput(
            target_number=params.target_number,
            account_reference=params.account_reference,
            window_minutes=params.window_minutes,
        ),
    )


def _handle_cross_case_tool(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, CrossCaseToolInput)
    return _run_analysis_tool(
        session,
        ctx,
        analysis_type="CROSS_CASE_CORRELATION",
        params=AnalysisParametersInput(target_identifier=params.target_identifier),
    )


class RecommendationDetailInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recommendation_id: str = Field(min_length=1, max_length=64)


class UpdateRecommendationStatusToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    recommendation_id: str = Field(min_length=1, max_length=64)
    status: str = Field(min_length=3, max_length=32)
    explanation: str | None = Field(default=None, max_length=512)


class GuidanceOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    case_id: str
    items: list[dict[str, Any]]
    summary: dict[str, Any] = Field(default_factory=dict)


def _guidance_refs_to_citations(ctx: AgentExecutionContext, prefix: str, refs) -> list[EvidenceCitation]:  # noqa: E501
    citations: list[EvidenceCitation] = []
    for idx, ref in enumerate(refs[:20]):
        citations.append(
            EvidenceCitationService.build_citation(
                citation_id=f"{prefix}-{idx}",
                case_number=ref.case_number or ctx.crime_number,
                evidence_filename=ref.source_filename,
                evidence_file_id=ref.evidence_file_id,
                relative_path=ref.source_relative_path,
                row_number=ref.row_number,
                page_number=ref.page_number,
                processing_job_id=ref.processing_job_id,
                source_sha256=ref.source_sha256,
            )
        )
    return citations


def _handle_guidance_completeness(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    overview = GuidanceService().run_assessment(session, ctx.actor, ctx.case_id)
    c = overview.completeness
    return ToolHandlerOutput(
        summary_text=(
            f"Available categories: {', '.join(c.available_categories) or 'None'}. "
            f"Missing: {', '.join(c.missing_categories) or 'None'}. "
            f"Unprocessed files: {c.unprocessed_files_count}, OCR unreviewed: {c.ocr_unreviewed_pages}."  # noqa: E501
        ),
        structured_data={"case_id": ctx.case_id, "items": [c.model_dump(mode="json")]},
        citations=[],
        warnings=list(c.data_quality_warnings),
    )


def _handle_guidance_gaps(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    overview = GuidanceService().run_assessment(session, ctx.actor, ctx.case_id)
    cits: list[EvidenceCitation] = []
    for idx, g in enumerate(overview.gaps):
        cits.extend(_guidance_refs_to_citations(ctx, f"gap-{idx}", g.source_references))
    return ToolHandlerOutput(
        summary_text=f"Detected {len(overview.gaps)} deterministic evidence gap(s).",
        structured_data={
            "case_id": ctx.case_id,
            "items": [g.model_dump(mode="json") for g in overview.gaps],
        },
        citations=cits[:30],
        warnings=[],
    )


def _handle_guidance_dq(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    overview = GuidanceService().run_assessment(session, ctx.actor, ctx.case_id)
    return ToolHandlerOutput(
        summary_text=f"Detected {len(overview.data_quality_issues)} data-quality warning(s).",
        structured_data={
            "case_id": ctx.case_id,
            "items": [d.model_dump(mode="json") for d in overview.data_quality_issues],
        },
        citations=[],
        warnings=list(overview.completeness.data_quality_warnings),
    )


def _handle_guidance_recommendations(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    overview = GuidanceService().run_assessment(session, ctx.actor, ctx.case_id)
    cits: list[EvidenceCitation] = []
    for idx, r in enumerate(overview.recommendations):
        cits.extend(_guidance_refs_to_citations(ctx, f"rec-{idx}", r.source_references))
    return ToolHandlerOutput(
        summary_text=f"Generated {len(overview.recommendations)} prioritized recommendation(s).",
        structured_data={
            "case_id": ctx.case_id,
            "items": [r.model_dump(mode="json") for r in overview.recommendations],
        },
        citations=cits[:30],
        warnings=[],
    )


def _handle_guidance_rec_detail(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, RecommendationDetailInput)
    try:
        detail = GuidanceService().get_recommendation_detail(
            session, ctx.actor, ctx.case_id, params.recommendation_id
        )
    except Exception as exc:
        raise ToolExecutionError("RECOMMENDATION_NOT_FOUND", str(exc)) from exc
    return ToolHandlerOutput(
        summary_text=f"{detail.recommendation.title} [{detail.recommendation.status}]",
        structured_data={
            "case_id": ctx.case_id,
            "items": [detail.model_dump(mode="json")],
        },
        citations=_guidance_refs_to_citations(
            ctx, "recdet", detail.recommendation.source_references
        ),
        warnings=[],
    )


def _handle_guidance_update_status(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, UpdateRecommendationStatusToolInput)
    allowed = {"REVIEWED", "ACCEPTED", "DISMISSED", "COMPLETED"}
    if params.status not in allowed:
        raise ToolExecutionError("INVALID_STATUS", f"Status must be one of {sorted(allowed)}.")
    try:
        detail = GuidanceService().update_recommendation_status(
            session,
            ctx.actor,
            ctx.case_id,
            params.recommendation_id,
            new_status=params.status,
            explanation=params.explanation,
        )
    except Exception as exc:
        raise ToolExecutionError("RECOMMENDATION_UPDATE_FAILED", str(exc)) from exc
    return ToolHandlerOutput(
        summary_text=(
            f"Updated recommendation '{detail.recommendation.title}' "
            f"to {detail.recommendation.status}."
        ),
        structured_data={
            "case_id": ctx.case_id,
            "items": [detail.model_dump(mode="json")],
        },
        citations=[],
        warnings=[],
    )


def _handle_guidance_inconsistencies(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    overview = GuidanceService().run_assessment(session, ctx.actor, ctx.case_id)
    unresolved = [d for d in overview.data_quality_issues if not d.is_reviewed]
    return ToolHandlerOutput(
        summary_text=f"Found {len(unresolved)} unresolved data inconsistency issue(s).",
        structured_data={
            "case_id": ctx.case_id,
            "items": [d.model_dump(mode="json") for d in unresolved],
        },
        citations=[],
        warnings=[],
    )


class LegalSearchToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    query: str | None = Field(default=None, max_length=128)
    act_code: str | None = Field(default=None, max_length=64)
    section_number: str | None = Field(default=None, max_length=64)
    topic: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=10, ge=1, le=25)


class LegalProvisionToolInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provision_id: str = Field(min_length=1, max_length=64)


class LegalOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: list[dict[str, Any]]
    disclaimer: str


def _handle_legal_search(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, LegalSearchToolInput)
    hits = LegalReferenceService().search_provisions(
        session,
        ctx.actor,
        query=params.query,
        act_code=params.act_code,
        section_number=params.section_number,
        topic=params.topic,
        limit=params.limit,
    )
    items = [
        {
            "provision_id": h.provision_id,
            "act_code": h.act_code,
            "section_number": h.section_number,
            "heading": h.heading,
            "version_identifier": h.version_identifier,
            "verification_status": h.verification_status,
            "official_source_url": h.official_source_url,
            "summary_text": h.summary_text,
        }
        for h in hits
    ]
    return ToolHandlerOutput(
        summary_text=(
            f"Found {len(items)} verified legal reference(s). Verify with Legal Cell."
            if items
            else "No verified local provisions matched query; provisions are never invented."
        ),
        structured_data={"items": items, "disclaimer": "Reference only; not a legal opinion."},
        citations=[],
        warnings=[],
    )


def _handle_legal_provision_detail(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, LegalProvisionToolInput)
    try:
        detail = LegalReferenceService().get_provision_detail(
            session, ctx.actor, params.provision_id
        )
    except Exception as exc:
        raise ToolExecutionError("LEGAL_PROVISION_NOT_FOUND", str(exc)) from exc
    prov = detail["provision"]
    act = detail["act"]
    sel = detail["selected_version"]
    return ToolHandlerOutput(
        summary_text=f"{act.short_name} Section {prov.section_number}: {prov.heading}",
        structured_data={
            "items": [
                {
                    "provision_id": prov.id,
                    "act_code": act.act_code,
                    "section_number": prov.section_number,
                    "heading": prov.heading,
                    "version_identifier": sel.version_identifier,
                    "official_source_url": sel.official_source_url,
                    "summary_text": sel.summary_text,
                    "applicability_status": detail["applicability"].status_label,
                }
            ],
            "disclaimer": detail["disclaimer"],
        },
        citations=[],
        warnings=[],
    )


def _handle_legal_version_meta(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    assert isinstance(params, LegalProvisionToolInput)
    return _handle_legal_provision_detail(session, ctx, params)


def _handle_legal_case_references(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    refs = LegalReferenceService().list_case_references(session, ctx.actor, ctx.case_id)
    return ToolHandlerOutput(
        summary_text=f"Case has {len(refs)} recorded legal reference advisory entry(ies).",
        structured_data={
            "items": refs,
            "disclaimer": "Case legal references require Legal Cell verification.",
        },
        citations=[],
        warnings=[],
    )


def _handle_legal_package_status(
    session: Session, ctx: AgentExecutionContext, params: BaseModel
) -> ToolHandlerOutput:
    del params
    pkgs = LegalReferenceService().get_package_status(session, ctx.actor)
    return ToolHandlerOutput(
        summary_text=f"Installed legal packages: {len(pkgs)}.",
        structured_data={
            "items": [
                {
                    "package_version": p["package_version"],
                    "status": p["status"],
                    "is_outdated": p["is_outdated"],
                    "provisions_count": p["provisions_count"],
                }
                for p in pkgs
            ],
            "disclaimer": "Offline package status only.",
        },
        citations=[],
        warnings=[
            "Active legal package is marked OUTDATED (>180 days since verification)."
            for p in pkgs
            if p.get("is_outdated")
        ],
    )


def build_default_tool_registry() -> ControlledToolRegistry:
    """Create the static allowlist registry containing only verified read-only tools."""
    registry = ControlledToolRegistry()
    specs = (
        RegisteredToolSpec(
            tool_id="case.summary",
            name="Get Active Case Summary",
            version="1.0.0",
            description="Return authorized metadata and status for the active investigation case.",
            input_schema=EmptyToolInput,
            output_schema=CaseSummaryOutput,
            required_permission=Permission.CASE_ACCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=1,
            handler=_handle_case_summary,
        ),
        RegisteredToolSpec(
            tool_id="evidence.list",
            name="List Authorized Evidence Files",
            version="1.0.0",
            description="List inventoried evidence files, hashes, and selections for the case.",
            input_schema=ListEvidenceInput,
            output_schema=ListEvidenceOutput,
            required_permission=Permission.EVIDENCE_PROCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=50,
            handler=_handle_list_evidence,
        ),
        RegisteredToolSpec(
            tool_id="evidence.metadata",
            name="Get Evidence File Metadata",
            version="1.0.0",
            description="Retrieve integrity baseline and observation details for one case file.",
            input_schema=EvidenceMetadataInput,
            output_schema=EvidenceMetadataOutput,
            required_permission=Permission.EVIDENCE_PROCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=1,
            handler=_handle_evidence_metadata,
        ),
        RegisteredToolSpec(
            tool_id="processing.jobs",
            name="Get Processing Job Status",
            version="1.0.0",
            description="Retrieve structured parsing job summaries for the active case.",
            input_schema=EmptyToolInput,
            output_schema=ProcessingJobsOutput,
            required_permission=Permission.EVIDENCE_PROCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=15,
            handler=_handle_processing_jobs,
        ),
        RegisteredToolSpec(
            tool_id="parsing.counts",
            name="Retrieve Parsed Record Counts",
            version="1.0.0",
            description=(
                "Return deterministic row counts across CDR, IPDR, CAF, BANK, and Rejected."
            ),
            input_schema=EmptyToolInput,
            output_schema=ParsedCountsOutput,
            required_permission=Permission.EVIDENCE_PROCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=10,
            handler=_handle_parsed_counts,
        ),
        RegisteredToolSpec(
            tool_id="ocr.status",
            name="Retrieve OCR Processing Status",
            version="1.0.0",
            description="Retrieve local OCR job progress, confidence warnings, and review counts.",
            input_schema=EmptyToolInput,
            output_schema=OcrStatusOutput,
            required_permission=Permission.EVIDENCE_PROCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=15,
            handler=_handle_ocr_status,
        ),
        RegisteredToolSpec(
            tool_id="evidence.citations",
            name="List Approved Evidence References",
            version="1.0.0",
            description="List SHA-256 baseline references and verified OCR extract citations.",
            input_schema=EmptyToolInput,
            output_schema=CitationsListOutput,
            required_permission=Permission.EVIDENCE_PROCESS,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=50,
            handler=_handle_evidence_citations,
        ),
        RegisteredToolSpec(
            tool_id="analysis.number_profile",
            name="Analyze Phone Number Profile",
            version="1.0.0",
            description="Run deterministic CDR/CAF profile analysis for a target phone number.",
            input_schema=TargetNumberToolInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_number_profile_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.contact_frequency",
            name="Rank Frequent Contacts",
            version="1.0.0",
            description="Rank incoming and outgoing CDR counterparties by count or duration.",
            input_schema=OptionalPhoneAnalysisInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_contact_frequency_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.time_activity",
            name="Analyze Time-Based Call Activity",
            version="1.0.0",
            description="Analyze busiest hours/days, night windows, spikes, and inactivity gaps.",
            input_schema=TimeActivityToolInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_time_activity_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.imei_imsi",
            name="Analyze IMEI and IMSI Associations",
            version="1.0.0",
            description="Detect phone-to-IMEI/IMSI mappings, multi-number devices, and CAF diffs.",
            input_schema=OptionalPhoneAnalysisInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_imei_imsi_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.ipdr",
            name="Analyze IPDR Sessions",
            version="1.0.0",
            description="Summarize IP frequency, ports, public/private scope, volumes, and NAT.",
            input_schema=EmptyToolInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_ipdr_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.bank",
            name="Analyze Bank Transactions",
            version="1.0.0",
            description="Decimal-exact bank totals, daily flows, counterparties, and indicators.",
            input_schema=BankAnalysisToolInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_bank_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.correlate_cdr_bank",
            name="Correlate Calls and Bank Transactions",
            version="1.0.0",
            description="Identify temporal overlaps within a configurable minute window.",
            input_schema=CdrBankCorrelationToolInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.INVESTIGATION_ANALYSIS,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_cdr_bank_corr_tool,
        ),
        RegisteredToolSpec(
            tool_id="analysis.cross_case",
            name="Search Authorized Common Identifiers",
            version="1.0.0",
            description=(
                "Discover shared phones, IMEIs, accounts, or IPs strictly across authorized cases."
            ),
            input_schema=CrossCaseToolInput,
            output_schema=AnalysisToolOutput,
            required_permission=Permission.CROSS_CASE_CORRELATION,
            requires_case_access=True,
            timeout_seconds=30.0,
            max_items_limit=50,
            handler=_handle_cross_case_tool,
        ),
        RegisteredToolSpec(
            tool_id="guidance.completeness",
            name="Get Case Completeness Assessment",
            version="1.0.0",
            description="Assess available vs missing evidence categories, OCR, & integrity.",
            input_schema=EmptyToolInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=20.0,
            max_items_limit=20,
            handler=_handle_guidance_completeness,
        ),
        RegisteredToolSpec(
            tool_id="guidance.gaps",
            name="Get Detected Evidence Gaps",
            version="1.0.0",
            description="Detect missing CAF/NAT/UTR links, unparsed files, & OCR gaps.",
            input_schema=EmptyToolInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=20.0,
            max_items_limit=50,
            handler=_handle_guidance_gaps,
        ),
        RegisteredToolSpec(
            tool_id="guidance.data_quality",
            name="Get Data Quality Warnings",
            version="1.0.0",
            description="Identify ambiguities, rejected rows, OCR review needs, & warnings.",
            input_schema=EmptyToolInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=20.0,
            max_items_limit=50,
            handler=_handle_guidance_dq,
        ),
        RegisteredToolSpec(
            tool_id="guidance.recommendations",
            name="Get Investigation Recommendations",
            version="1.0.0",
            description="Generate explainable, prioritized next-step verification recommendations.",
            input_schema=EmptyToolInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=20.0,
            max_items_limit=50,
            handler=_handle_guidance_recommendations,
        ),
        RegisteredToolSpec(
            tool_id="guidance.recommendation_detail",
            name="Get Recommendation Details",
            version="1.0.0",
            description="Inspect full explanation, provenance, and status history for one item.",
            input_schema=RecommendationDetailInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=1,
            handler=_handle_guidance_rec_detail,
        ),
        RegisteredToolSpec(
            tool_id="guidance.update_recommendation_status",
            name="Update Recommendation Status",
            version="1.0.0",
            description="Update IO review status (REVIEWED/ACCEPTED/DISMISSED/COMPLETED).",
            input_schema=UpdateRecommendationStatusToolInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=1,
            handler=_handle_guidance_update_status,
        ),
        RegisteredToolSpec(
            tool_id="guidance.inconsistencies",
            name="Get Unresolved Inconsistencies",
            version="1.0.0",
            description="List unreviewed conflicting subscriber/IMEI/bank records preserving both.",
            input_schema=EmptyToolInput,
            output_schema=GuidanceOutput,
            required_permission=Permission.INVESTIGATION_GUIDANCE,
            requires_case_access=True,
            timeout_seconds=20.0,
            max_items_limit=50,
            handler=_handle_guidance_inconsistencies,
        ),
        RegisteredToolSpec(
            tool_id="legal.search",
            name="Search Legal Provisions",
            version="1.0.0",
            description="Search verified offline Indian Acts, sections, & keywords.",
            input_schema=LegalSearchToolInput,
            output_schema=LegalOutput,
            required_permission=Permission.LEGAL_REFERENCE_VIEW,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=25,
            handler=_handle_legal_search,
        ),
        RegisteredToolSpec(
            tool_id="legal.provision_detail",
            name="Get Legal Provision Details",
            version="1.0.0",
            description="Retrieve versioned summary/text, amendments, and official URL.",
            input_schema=LegalProvisionToolInput,
            output_schema=LegalOutput,
            required_permission=Permission.LEGAL_REFERENCE_VIEW,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=1,
            handler=_handle_legal_provision_detail,
        ),
        RegisteredToolSpec(
            tool_id="legal.version_metadata",
            name="Get Applicable Legal Version Metadata",
            version="1.0.0",
            description="Inspect effective date, transition flags, and version metadata.",
            input_schema=LegalProvisionToolInput,
            output_schema=LegalOutput,
            required_permission=Permission.LEGAL_REFERENCE_VIEW,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=1,
            handler=_handle_legal_version_meta,
        ),
        RegisteredToolSpec(
            tool_id="legal.case_references",
            name="Get Case-Linked Legal References",
            version="1.0.0",
            description="List human-verified legal reference records scoped to active case.",
            input_schema=EmptyToolInput,
            output_schema=LegalOutput,
            required_permission=Permission.LEGAL_REFERENCE_VIEW,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=25,
            handler=_handle_legal_case_references,
        ),
        RegisteredToolSpec(
            tool_id="legal.package_status",
            name="Get Legal Source Verification Status",
            version="1.0.0",
            description="Inspect offline legal package version, SHA-256 status, & staleness.",
            input_schema=EmptyToolInput,
            output_schema=LegalOutput,
            required_permission=Permission.LEGAL_REFERENCE_VIEW,
            requires_case_access=True,
            timeout_seconds=10.0,
            max_items_limit=10,
            handler=_handle_legal_package_status,
        ),
    )
    for spec in specs:
        registry.register(spec)
    return registry
