"""Case-scoped repository for parsed records, rejections, warnings, and jobs."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.database.parsing_models import (
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
    ProcessingFileSummaryModel,
    ProcessingJobModel,
    ProcessingWarningModel,
    RejectedRecordModel,
)
from app.parsing.contracts import ValidationOutcome
from app.schemas.evidence import EvidenceClassification
from app.schemas.parsing import (
    ParsedRecordDTO,
    ParsedRecordListResponse,
    ProcessingFileSummaryDTO,
    ProcessingJobDTO,
    ProcessingWarningDTO,
    RejectedRecordDTO,
    RejectedRecordListResponse,
)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


def _serialize_val(val: Any) -> Any:
    if isinstance(val, Decimal):
        return str(val)
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return val


class ParsedRecordRepository:
    """Persists bounded batches and serves strictly case-scoped record review queries."""

    def insert_batch(
        self, session: Session, objects: list[object], *, batch_size: int = 2000
    ) -> None:
        """Persist ORM record instances in bounded batches to control RAM usage."""
        for start in range(0, len(objects), batch_size):
            chunk = objects[start : start + batch_size]
            session.bulk_save_objects(chunk)
            session.flush()

    def get_job_dto(
        self, session: Session, *, case_id: str, job_id: str, include_details: bool = True
    ) -> ProcessingJobDTO | None:
        job = session.execute(
            select(ProcessingJobModel).where(
                ProcessingJobModel.id == job_id,
                ProcessingJobModel.case_id == case_id,
            )
        ).scalar_one_or_none()
        if job is None:
            return None

        summaries: list[ProcessingFileSummaryDTO] = []
        warnings: list[ProcessingWarningDTO] = []
        if include_details:
            sum_rows = (
                session.execute(
                    select(ProcessingFileSummaryModel).where(
                        ProcessingFileSummaryModel.job_id == job.id,
                        ProcessingFileSummaryModel.case_id == case_id,
                    )
                )
                .scalars()
                .all()
            )
            summaries = [
                ProcessingFileSummaryDTO(
                    id=s.id,
                    evidence_file_id=s.evidence_file_id,
                    parser_name=s.parser_name,
                    parser_version=s.parser_version,
                    mapping_id=s.mapping_id,
                    mapping_version=s.mapping_version,
                    status=s.status,
                    integrity_verified_sha256=s.integrity_verified_sha256,
                    rows_read=s.rows_read,
                    accepted_count=s.accepted_count,
                    warning_count=s.warning_count,
                    rejected_count=s.rejected_count,
                    needs_review_count=s.needs_review_count,
                    duration_ms=s.duration_ms,
                    message=s.message,
                )
                for s in sum_rows
            ]
            warn_rows = (
                session.execute(
                    select(ProcessingWarningModel)
                    .where(
                        ProcessingWarningModel.job_id == job.id,
                        ProcessingWarningModel.case_id == case_id,
                    )
                    .order_by(desc(ProcessingWarningModel.created_at))
                    .limit(100)
                )
                .scalars()
                .all()
            )
            warnings = [
                ProcessingWarningDTO(
                    id=w.id,
                    evidence_file_id=w.evidence_file_id,
                    source_row_number=w.source_row_number,
                    source_page_number=w.source_page_number,
                    warning_code=w.warning_code,
                    message=w.message,
                    created_at=_as_utc(w.created_at),
                )
                for w in warn_rows
            ]

        return ProcessingJobDTO(
            id=job.id,
            case_id=job.case_id,
            initiated_by_id=job.initiated_by_id,
            status=job.status,  # type: ignore[arg-type]
            total_files=job.total_files,
            processed_files=job.processed_files,
            failed_files=job.failed_files,
            total_rows_read=job.total_rows_read,
            accepted_rows=job.accepted_rows,
            accepted_with_warnings_rows=job.accepted_with_warnings_rows,
            rejected_rows=job.rejected_rows,
            needs_review_rows=job.needs_review_rows,
            cancel_requested=job.cancel_requested,
            duration_ms=job.duration_ms,
            summary_message=job.summary_message,
            created_at=_as_utc(job.created_at),
            started_at=_as_utc_opt(job.started_at),
            completed_at=_as_utc_opt(job.completed_at),
            file_summaries=summaries,
            warnings=warnings,
        )

    def list_jobs(
        self, session: Session, *, case_id: str, limit: int = 25
    ) -> list[ProcessingJobDTO]:
        rows = (
            session.execute(
                select(ProcessingJobModel)
                .where(ProcessingJobModel.case_id == case_id)
                .order_by(desc(ProcessingJobModel.created_at))
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [
            dto
            for r in rows
            if (
                dto := self.get_job_dto(
                    session, case_id=case_id, job_id=r.id, include_details=True
                )
            )
            is not None
        ]

    def list_parsed_records(
        self,
        session: Session,
        *,
        case_id: str,
        category: EvidenceClassification,
        job_id: str | None = None,
        evidence_file_id: str | None = None,
        outcome: ValidationOutcome | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> ParsedRecordListResponse:
        model_map = {
            EvidenceClassification.CDR: ParsedCdrRecordModel,
            EvidenceClassification.IPDR: ParsedIpdrRecordModel,
            EvidenceClassification.CAF: ParsedCafRecordModel,
            EvidenceClassification.BANK: ParsedBankTransactionModel,
        }
        model_cls = model_map.get(category)
        if model_cls is None:
            return ParsedRecordListResponse(
                items=[], total=0, page=1, page_size=page_size, total_pages=1
            )

        stmt = select(model_cls).where(model_cls.case_id == case_id)
        if job_id:
            stmt = stmt.where(model_cls.job_id == job_id)
        if evidence_file_id:
            stmt = stmt.where(model_cls.evidence_file_id == evidence_file_id)
        if outcome is not None:
            stmt = stmt.where(model_cls.validation_outcome == outcome.value)

        total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        offset = (page - 1) * page_size

        rows = (
            session.execute(
                stmt.order_by(
                    desc(model_cls.processed_at),
                    model_cls.source_row_number.asc(),
                    model_cls.source_page_number.asc(),
                )
                .limit(page_size)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        return ParsedRecordListResponse(
            items=[self._to_record_dto(row, category) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    def list_rejected_records(
        self,
        session: Session,
        *,
        case_id: str,
        job_id: str | None = None,
        evidence_file_id: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> RejectedRecordListResponse:
        stmt = select(RejectedRecordModel).where(RejectedRecordModel.case_id == case_id)
        if job_id:
            stmt = stmt.where(RejectedRecordModel.job_id == job_id)
        if evidence_file_id:
            stmt = stmt.where(RejectedRecordModel.evidence_file_id == evidence_file_id)

        total = int(session.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
        page = max(page, 1)
        page_size = min(max(page_size, 1), 100)
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
        offset = (page - 1) * page_size

        rows = (
            session.execute(
                stmt.order_by(desc(RejectedRecordModel.processed_at))
                .limit(page_size)
                .offset(offset)
            )
            .scalars()
            .all()
        )
        items = [
            RejectedRecordDTO(
                id=r.id,
                case_id=r.case_id,
                job_id=r.job_id,
                evidence_file_id=r.evidence_file_id,
                source_filename=r.source_filename,
                source_relative_path=r.source_relative_path,
                source_row_number=r.source_row_number,
                source_page_number=r.source_page_number,
                parser_name=r.parser_name,
                parser_version=r.parser_version,
                source_sha256=r.source_sha256,
                processed_at=_as_utc(r.processed_at),
                outcome=r.outcome,
                validation_rule=r.validation_rule,
                reason=r.reason,
                raw_preview=json.loads(r.raw_preview_json),
            )
            for r in rows
        ]
        return RejectedRecordListResponse(
            items=items,
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )

    @staticmethod
    def _to_record_dto(row: object, category: EvidenceClassification) -> ParsedRecordDTO:
        base_cols = {
            "id",
            "case_id",
            "job_id",
            "evidence_file_id",
            "source_filename",
            "source_relative_path",
            "source_row_number",
            "source_page_number",
            "parser_name",
            "parser_version",
            "source_sha256",
            "processed_at",
            "validation_outcome",
            "validation_notes",
            "extra_fields_json",
        }
        fields: dict[str, Any] = {}
        for col in row.__table__.columns:  # type: ignore[attr-defined]
            if col.name not in base_cols:
                fields[col.name] = _serialize_val(getattr(row, col.name))

        return ParsedRecordDTO(
            id=row.id,  # type: ignore[attr-defined]
            case_id=row.case_id,  # type: ignore[attr-defined]
            job_id=row.job_id,  # type: ignore[attr-defined]
            evidence_file_id=row.evidence_file_id,  # type: ignore[attr-defined]
            category=category,
            source_filename=row.source_filename,  # type: ignore[attr-defined]
            source_relative_path=row.source_relative_path,  # type: ignore[attr-defined]
            source_row_number=row.source_row_number,  # type: ignore[attr-defined]
            source_page_number=row.source_page_number,  # type: ignore[attr-defined]
            parser_name=row.parser_name,  # type: ignore[attr-defined]
            parser_version=row.parser_version,  # type: ignore[attr-defined]
            source_sha256=row.source_sha256,  # type: ignore[attr-defined]
            processed_at=_as_utc(row.processed_at),  # type: ignore[attr-defined]
            validation_outcome=ValidationOutcome(row.validation_outcome),  # type: ignore[attr-defined]
            validation_notes=row.validation_notes,  # type: ignore[attr-defined]
            fields=fields,
            extra_fields=json.loads(row.extra_fields_json),  # type: ignore[attr-defined]
        )
