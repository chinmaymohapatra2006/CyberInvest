"""Case-scoped repository for OCR jobs, page outputs, reviewed versions, and Prompt 6 bridge."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime

from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from app.database.ocr_models import (
    OcrJobModel,
    OcrPageResultModel,
    OcrProcessingWarningModel,
    OcrReviewedVersionModel,
)
from app.schemas.ocr import (
    OcrJobDTO,
    OcrPageListResponse,
    OcrPageResultDTO,
    OcrReviewedVersionDTO,
    OcrWarningDTO,
    VerifiedOcrExtractDTO,
)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


class OcrRepository:
    """Strictly case-scoped queries for OCR metadata and page provenance."""

    def get_job_dto(
        self, session: Session, *, case_id: str, job_id: str, include_warnings: bool = True
    ) -> OcrJobDTO | None:
        job = session.execute(
            select(OcrJobModel).where(
                OcrJobModel.id == job_id,
                OcrJobModel.case_id == case_id,
            )
        ).scalar_one_or_none()
        if job is None:
            return None

        warnings: list[OcrWarningDTO] = []
        if include_warnings:
            warn_rows = (
                session.execute(
                    select(OcrProcessingWarningModel)
                    .where(
                        OcrProcessingWarningModel.job_id == job.id,
                        OcrProcessingWarningModel.case_id == case_id,
                    )
                    .order_by(desc(OcrProcessingWarningModel.created_at))
                    .limit(100)
                )
                .scalars()
                .all()
            )
            warnings = [
                OcrWarningDTO(
                    id=w.id,
                    evidence_file_id=w.evidence_file_id,
                    page_number=w.page_number,
                    warning_code=w.warning_code,
                    message=w.message,
                    created_at=_as_utc(w.created_at),
                )
                for w in warn_rows
            ]

        pre_raw = json.loads(job.preprocessing_options_json)
        pre_opts = pre_raw if isinstance(pre_raw, list) else []
        return OcrJobDTO(
            id=job.id,
            case_id=job.case_id,
            initiated_by_id=job.initiated_by_id,
            status=job.status,  # type: ignore[arg-type]
            ocr_engine_name=job.ocr_engine_name,
            ocr_engine_version=job.ocr_engine_version,
            requested_languages=job.requested_languages,
            low_confidence_threshold=job.low_confidence_threshold,
            preprocessing_options=pre_opts,
            total_files=job.total_files,
            processed_files=job.processed_files,
            failed_files=job.failed_files,
            total_pages=job.total_pages,
            processed_pages=job.processed_pages,
            low_confidence_pages=job.low_confidence_pages,
            failed_pages=job.failed_pages,
            cancel_requested=job.cancel_requested,
            duration_ms=job.duration_ms,
            summary_message=job.summary_message,
            created_at=_as_utc(job.created_at),
            started_at=_as_utc_opt(job.started_at),
            completed_at=_as_utc_opt(job.completed_at),
            warnings=warnings,
        )

    def list_jobs(self, session: Session, *, case_id: str, limit: int = 50) -> list[OcrJobDTO]:
        rows = (
            session.execute(
                select(OcrJobModel)
                .where(OcrJobModel.case_id == case_id)
                .order_by(desc(OcrJobModel.created_at))
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [
            dto
            for r in rows
            if (dto := self.get_job_dto(session, case_id=case_id, job_id=r.id)) is not None
        ]

    def list_pages(
        self,
        session: Session,
        *,
        case_id: str,
        job_id: str | None = None,
        evidence_file_id: str | None = None,
        low_confidence_only: bool = False,
        review_status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> OcrPageListResponse:
        stmt = select(OcrPageResultModel).where(OcrPageResultModel.case_id == case_id)
        if job_id:
            stmt = stmt.where(OcrPageResultModel.job_id == job_id)
        if evidence_file_id:
            stmt = stmt.where(OcrPageResultModel.evidence_file_id == evidence_file_id)
        if low_confidence_only:
            stmt = stmt.where(OcrPageResultModel.is_low_confidence.is_(True))
        if review_status:
            stmt = stmt.where(OcrPageResultModel.review_status == review_status)

        total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        offset = (page - 1) * page_size

        rows = (
            session.execute(
                stmt.order_by(
                    desc(OcrPageResultModel.processed_at),
                    asc(OcrPageResultModel.page_number),
                )
                .limit(page_size)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        items = [self._to_page_dto(session, row) for row in rows]
        return OcrPageListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def get_page_dto(
        self, session: Session, *, case_id: str, page_id: str
    ) -> OcrPageResultDTO | None:
        row = session.execute(
            select(OcrPageResultModel).where(
                OcrPageResultModel.id == page_id,
                OcrPageResultModel.case_id == case_id,
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return self._to_page_dto(session, row)

    def list_reviewed_versions(
        self, session: Session, *, case_id: str, page_id: str
    ) -> list[OcrReviewedVersionDTO]:
        rows = (
            session.execute(
                select(OcrReviewedVersionModel)
                .where(
                    OcrReviewedVersionModel.case_id == case_id,
                    OcrReviewedVersionModel.ocr_page_result_id == page_id,
                )
                .order_by(asc(OcrReviewedVersionModel.version_number))
            )
            .scalars()
            .all()
        )
        return [
            OcrReviewedVersionDTO(
                id=r.id,
                case_id=r.case_id,
                ocr_page_result_id=r.ocr_page_result_id,
                version_number=r.version_number,
                decision=r.decision,  # type: ignore[arg-type]
                reviewed_text=r.reviewed_text,
                review_notes=r.review_notes,
                original_confidence_score=r.original_confidence_score,
                created_by_id=r.created_by_id,
                created_at=_as_utc(r.created_at),
            )
            for r in rows
        ]

    def list_verified_extracts(
        self,
        session: Session,
        *,
        case_id: str,
        evidence_file_id: str | None = None,
        job_id: str | None = None,
    ) -> list[VerifiedOcrExtractDTO]:
        """Prompt 6 integration: never exposes unreviewed low-confidence or rejected OCR."""
        stmt = select(OcrPageResultModel).where(
            OcrPageResultModel.case_id == case_id,
            OcrPageResultModel.processing_status == "COMPLETED",
            OcrPageResultModel.review_status != "REJECTED",
        )
        if evidence_file_id:
            stmt = stmt.where(OcrPageResultModel.evidence_file_id == evidence_file_id)
        if job_id:
            stmt = stmt.where(OcrPageResultModel.job_id == job_id)

        rows = (
            session.execute(
                stmt.order_by(
                    asc(OcrPageResultModel.evidence_file_id),
                    asc(OcrPageResultModel.page_number),
                )
            )
            .scalars()
            .all()
        )

        verified: list[VerifiedOcrExtractDTO] = []
        for row in rows:
            # Block unreviewed low-confidence pages from downstream consumption.
            if row.is_low_confidence and row.review_status != "ACCEPTED":
                continue
            latest_ver = self._latest_version(session, case_id=case_id, page_id=row.id)
            if latest_ver is not None and latest_ver.decision == "REJECTED":
                continue
            if latest_ver is not None and latest_ver.decision in {"ACCEPTED", "CORRECTED"}:
                text_out = latest_ver.reviewed_text
                text_source = "REVIEWED_VERSION"
            else:
                text_out = row.extracted_text
                text_source = "ORIGINAL_OCR"

            verified.append(
                VerifiedOcrExtractDTO(
                    ocr_page_result_id=row.id,
                    case_id=row.case_id,
                    job_id=row.job_id,
                    evidence_file_id=row.evidence_file_id,
                    source_filename=row.source_filename,
                    source_relative_path=row.source_relative_path,
                    source_sha256=row.source_sha256,
                    page_number=row.page_number,
                    output_label=row.output_label,
                    confidence_score=row.confidence_score,
                    is_low_confidence=row.is_low_confidence,
                    review_status=row.review_status,  # type: ignore[arg-type]
                    text_source=text_source,  # type: ignore[arg-type]
                    verified_text=text_out,
                    ocr_engine_name=row.ocr_engine_name,
                    ocr_engine_version=row.ocr_engine_version,
                    language_config=row.language_config,
                )
            )
        return verified

    def _latest_version(
        self, session: Session, *, case_id: str, page_id: str
    ) -> OcrReviewedVersionModel | None:
        return session.execute(
            select(OcrReviewedVersionModel)
            .where(
                OcrReviewedVersionModel.case_id == case_id,
                OcrReviewedVersionModel.ocr_page_result_id == page_id,
            )
            .order_by(desc(OcrReviewedVersionModel.version_number))
            .limit(1)
        ).scalar_one_or_none()

    def _to_page_dto(self, session: Session, row: OcrPageResultModel) -> OcrPageResultDTO:
        versions = self.list_reviewed_versions(session, case_id=row.case_id, page_id=row.id)
        latest_text = versions[-1].reviewed_text if versions else None
        return OcrPageResultDTO(
            id=row.id,
            case_id=row.case_id,
            job_id=row.job_id,
            evidence_file_id=row.evidence_file_id,
            source_filename=row.source_filename,
            source_relative_path=row.source_relative_path,
            source_sha256=row.source_sha256,
            page_number=row.page_number,
            ocr_engine_name=row.ocr_engine_name,
            ocr_engine_version=row.ocr_engine_version,
            language_config=row.language_config,
            preprocessing_applied=json.loads(row.preprocessing_applied_json),
            output_label=row.output_label,
            extracted_text=row.extracted_text,
            confidence_score=row.confidence_score,
            is_low_confidence=row.is_low_confidence,
            processing_status=row.processing_status,
            warning_detail=row.warning_detail,
            error_detail=row.error_detail,
            duration_ms=row.duration_ms,
            processed_at=_as_utc(row.processed_at),
            review_status=row.review_status,  # type: ignore[arg-type]
            reviewed_by_id=row.reviewed_by_id,
            reviewed_at=_as_utc_opt(row.reviewed_at),
            review_notes=row.review_notes,
            latest_reviewed_text=latest_text,
            reviewed_version_count=len(versions),
        )
