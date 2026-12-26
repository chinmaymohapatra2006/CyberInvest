"""Import orchestration, column mapping persistence, and processing-job manager.

Purpose:
    Coordinates explicit processing confirmation, pre-parse SHA-256 baseline
    verification, column mapping preview/override, bounded batch extraction,
    cancellation, restart recovery, and audit logging.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.config import AppSettings
from app.database import DatabaseManager
from app.database.evidence_models import (
    EvidenceFileModel,
    EvidenceFolderAssignmentModel,
    EvidenceSelectionModel,
)
from app.database.parsing_models import (
    ColumnMappingModel,
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
    ProcessingFileSummaryModel,
    ProcessingJobModel,
    ProcessingWarningModel,
    RejectedRecordModel,
)
from app.evidence.filesystem_guard import PathSecurityError
from app.evidence.integrity import IntegrityVerificationService
from app.evidence.safe_file_access import SafeFileAccessService
from app.exceptions import (
    ConflictAppError,
    NotFoundAppError,
    RateLimitAppError,
    ValidationAppError,
)
from app.parsing.column_mapping import detect_headers_and_suggest_mapping
from app.parsing.contracts import (
    ExtractedRowPayload,
    FormatParseError,
    FormatRequiresOcrError,
    ParseCancelledError,
    ParserLimits,
    PdfPageText,
    ProvenanceContext,
    TabularRow,
    ValidationOutcome,
)
from app.parsing.extractors import (
    extract_bank_from_pdf,
    extract_bank_from_row,
    extract_caf_from_pdf,
    extract_caf_from_row,
    extract_cdr_from_row,
    extract_ipdr_from_row,
)
from app.parsing.format_validation import validate_format_before_parse
from app.parsing.provenance import build_common_record_kwargs, make_provenance_context
from app.parsing.registry import ParserRegistry
from app.parsing.repository import ParsedRecordRepository
from app.schemas.evidence import (
    EvidenceCategory,
    EvidenceClassification,
    IntegrityStatus,
    SignatureStatus,
)
from app.schemas.parsing import (
    ColumnMappingDTO,
    ColumnMappingSaveRequest,
    MappingPreviewResponse,
    ProcessingJobDTO,
)
from app.security import ActorContext, AuthorizationService, Permission

_ACTIVE_JOB_LOCK = threading.Lock()
_JOB_CANCEL_EVENTS: dict[str, threading.Event] = {}


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


class ProcessingJobManager:
    """Orchestrates column mapping, integrity re-verification, and bounded parsing jobs."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        case_authz: CaseAuthorizationService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
        file_access: SafeFileAccessService | None = None,
    ) -> None:
        self._settings = settings
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)
        self._file_access = file_access or SafeFileAccessService()
        self._integrity = IntegrityVerificationService(
            settings,
            case_authz=self._case_authz,
            authz_service=self._authz,
            audit_service=self._audit,
            file_access=self._file_access,
        )
        self._registry = ParserRegistry()
        self._repo = ParsedRecordRepository()

    def _limits(self) -> ParserLimits:
        return ParserLimits(
            max_rows=self._settings.parsing_max_rows_per_file,
            max_columns=self._settings.parsing_max_columns,
            max_xlsx_uncompressed_bytes=self._settings.parsing_max_xlsx_uncompressed_bytes,
            max_xlsx_compression_ratio=self._settings.parsing_max_xlsx_compression_ratio,
        )

    def preview_mapping(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        file_id: str,
    ) -> MappingPreviewResponse:
        """Detect headers and suggest mappings after verifying case access & file integrity."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        ev_file, _ = self._integrity.verify_file_integrity(
            session, actor, case_id=case_row.id, file_id=file_id
        )
        if ev_file.integrity_status != IntegrityStatus.MATCH.value:
            raise ConflictAppError(
                error_code="EVIDENCE_INTEGRITY_FAILED",
                message=(
                    f"File '{ev_file.filename}' failed integrity verification "
                    f"({ev_file.integrity_status}) and cannot be mapped/parsed."
                ),
            )

        classification = EvidenceClassification(ev_file.classification)
        category = EvidenceCategory(ev_file.detected_category)
        binding = self._registry.select_parser(
            file_category=category, classification=classification
        )

        folder = self._require_active_folder(session, case_row.id, ev_file.folder_assignment_id)
        approved_root = Path(folder.folder_path_resolved)

        sample_rows: list[TabularRow] = []
        if binding.mode == "TABULAR":
            with self._file_access.open_readonly(approved_root, ev_file.relative_path) as (
                stream,
                size_bytes,
                _,
            ):
                validate_format_before_parse(
                    stream,
                    category=category,
                    signature_status=SignatureStatus(ev_file.signature_status),
                    file_size_bytes=size_bytes,
                    max_file_size_bytes=self._settings.evidence_max_file_size_bytes,
                    limits=self._limits(),
                )
                for r in binding.reader.iter_rows(stream, limits=self._limits()):  # type: ignore[attr-defined]
                    sample_rows.append(r)
                    if len(sample_rows) >= 25:
                        break

        suggestion = detect_headers_and_suggest_mapping(sample_rows, category=classification)
        saved = self._latest_mapping(session, case_id=case_row.id, file_id=ev_file.id)

        return MappingPreviewResponse(
            evidence_file_id=ev_file.id,
            case_id=case_row.id,
            classification=classification,
            header_row_index=suggestion.header_row_index,
            detected_headers=suggestion.detected_headers,
            suggested_mappings=suggestion.suggested_mappings,
            confidence=suggestion.confidence,
            reasons=suggestion.reasons,
            ambiguous_fields=suggestion.ambiguous_fields,
            saved_mapping_id=saved.id if saved else None,
            saved_mapping_version=saved.mapping_version if saved else None,
            saved_mappings=json.loads(saved.mappings_json) if saved else None,
        )

    def save_mapping(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        file_id: str,
        payload: ColumnMappingSaveRequest,
    ) -> ColumnMappingDTO:
        """Persist IO-confirmed/corrected column mapping as a new version."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        ev_file = session.execute(
            select(EvidenceFileModel).where(
                EvidenceFileModel.id == file_id,
                EvidenceFileModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if ev_file is None:
            raise NotFoundAppError(
                error_code="EVIDENCE_FILE_NOT_FOUND",
                message="Authorized evidence file was not found.",
            )

        prev = self._latest_mapping(session, case_id=case_row.id, file_id=ev_file.id)
        next_ver = (prev.mapping_version + 1) if prev else 1
        now = datetime.now(UTC)

        cleaned_mappings = {
            k.strip(): v.strip()
            for k, v in payload.mappings.items()
            if k.strip() and v.strip()
        }
        row = ColumnMappingModel(
            id=str(uuid.uuid4()),
            case_id=case_row.id,
            evidence_file_id=ev_file.id,
            category=ev_file.classification,
            mapping_version=next_ver,
            header_row_index=payload.header_row_index,
            detected_headers_json=json.dumps(list(cleaned_mappings.values()), ensure_ascii=True),
            mappings_json=json.dumps(cleaned_mappings, sort_keys=True, ensure_ascii=True),
            confidence_json="{}",
            ambiguous_fields_json="[]",
            is_confirmed=True,
            confirmed_by_id=actor.user_id,
            confirmed_at=now,
            created_at=now,
        )
        session.add(row)
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="COLUMN_MAPPING_UPDATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "evidence_file_id": ev_file.id,
                    "mapping_id": row.id,
                    "mapping_version": next_ver,
                },
            ),
        )
        return ColumnMappingDTO(
            id=row.id,
            case_id=row.case_id,
            evidence_file_id=row.evidence_file_id,
            category=EvidenceClassification(row.category),
            mapping_version=row.mapping_version,
            header_row_index=row.header_row_index,
            detected_headers=json.loads(row.detected_headers_json),
            mappings=cleaned_mappings,
            ambiguous_fields=[],
            is_confirmed=row.is_confirmed,
            confirmed_at=_as_utc_opt(row.confirmed_at),
        )

    def start_processing_job(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        evidence_file_ids: list[str],
        confirm_processing: bool,
        db_manager: DatabaseManager | None = None,
        run_async: bool = True,
    ) -> ProcessingJobDTO:
        """Validate explicit confirmation, selection & integrity, then queue/run parsing job."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        if not confirm_processing:
            raise ValidationAppError(
                "Explicit processing confirmation is required before parsing evidence."
            )

        unique_ids = list(dict.fromkeys(evidence_file_ids))
        files = (
            session.execute(
                select(EvidenceFileModel).where(
                    EvidenceFileModel.case_id == case_row.id,
                    EvidenceFileModel.id.in_(unique_ids),
                )
            )
            .scalars()
            .all()
        )
        if len(files) != len(unique_ids):
            raise NotFoundAppError(
                error_code="EVIDENCE_FILE_NOT_FOUND",
                message="One or more requested evidence files were not found in this case.",
            )

        # Require files to be actively selected in evidence_selections.
        selected_rows = (
            session.execute(
                select(EvidenceSelectionModel.evidence_file_id).where(
                    EvidenceSelectionModel.case_id == case_row.id,
                    EvidenceSelectionModel.evidence_file_id.in_(unique_ids),
                    EvidenceSelectionModel.is_selected.is_(True),
                )
            )
            .scalars()
            .all()
        )
        if len(set(selected_rows)) != len(unique_ids):
            raise ConflictAppError(
                error_code="EVIDENCE_NOT_SELECTED",
                message=(
                    "All files must be explicitly selected in the evidence inventory "
                    "before processing."
                ),
            )

        # Mandatory pre-processing SHA-256 baseline verification for every file!
        verified_hashes: dict[str, str] = {}
        for ev_file in files:
            checked_file, obs = self._integrity.verify_file_integrity(
                session, actor, case_id=case_row.id, file_id=ev_file.id
            )
            if (
                checked_file.integrity_status != IntegrityStatus.MATCH.value
                or obs.hash_value is None
            ):
                session.commit()
                raise ConflictAppError(
                    error_code="EVIDENCE_INTEGRITY_MISMATCH",
                    message=(
                        f"Processing blocked: '{checked_file.filename}' integrity check returned "
                        f"{checked_file.integrity_status}."
                    ),
                )
            verified_hashes[checked_file.id] = obs.hash_value

        with _ACTIVE_JOB_LOCK:
            global_active = session.execute(
                select(func.count(ProcessingJobModel.id)).where(
                    ProcessingJobModel.status.in_(["QUEUED", "RUNNING"])
                )
            ).scalar_one()
            if int(global_active) >= self._settings.parsing_max_concurrent_jobs:
                raise RateLimitAppError(
                    message=(
                        "Maximum concurrent processing jobs reached. "
                        "Wait for active jobs to finish."
                    )
                )

            now = datetime.now(UTC)
            job_id = str(uuid.uuid4())
            job = ProcessingJobModel(
                id=job_id,
                case_id=case_row.id,
                initiated_by_id=actor.user_id,
                status="QUEUED",
                total_files=len(files),
                processed_files=0,
                failed_files=0,
                total_rows_read=0,
                accepted_rows=0,
                accepted_with_warnings_rows=0,
                rejected_rows=0,
                needs_review_rows=0,
                cancel_requested=False,
                duration_ms=0,
                summary_message="Processing job queued.",
                created_at=now,
            )
            session.add(job)
            session.flush()

            self._audit.record(
                session,
                AuditEventInput(
                    event_type="PARSING_JOB_CONFIRMED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "job_id": job_id,
                        "file_count": len(files),
                    },
                ),
            )
            session.commit()

            cancel_ev = threading.Event()
            _JOB_CANCEL_EVENTS[job_id] = cancel_ev

        if not run_async or db_manager is None:
            try:
                self._execute_job(
                    session,
                    job=job,
                    file_ids=unique_ids,
                    verified_hashes=verified_hashes,
                    actor=actor,
                    cancel_ev=cancel_ev,
                )
                return self._repo.get_job_dto(session, case_id=case_row.id, job_id=job_id)  # type: ignore[return-value]
            finally:
                _JOB_CANCEL_EVENTS.pop(job_id, None)

        worker = threading.Thread(
            target=self._run_bg_job,
            kwargs={
                "db_manager": db_manager,
                "job_id": job_id,
                "case_id": case_row.id,
                "file_ids": unique_ids,
                "verified_hashes": verified_hashes,
                "actor": actor,
                "cancel_ev": cancel_ev,
            },
            daemon=True,
        )
        worker.start()
        return self._repo.get_job_dto(session, case_id=case_row.id, job_id=job_id)  # type: ignore[return-value]

    def _run_bg_job(
        self,
        *,
        db_manager: DatabaseManager,
        job_id: str,
        case_id: str,
        file_ids: list[str],
        verified_hashes: dict[str, str],
        actor: ActorContext,
        cancel_ev: threading.Event,
    ) -> None:
        try:
            with db_manager.session_scope() as bg_session:
                job = bg_session.execute(
                    select(ProcessingJobModel).where(
                        ProcessingJobModel.id == job_id,
                        ProcessingJobModel.case_id == case_id,
                    )
                ).scalar_one_or_none()
                if job is None:
                    return
                if job.cancel_requested or cancel_ev.is_set():
                    job.status = "CANCELLED"
                    job.completed_at = datetime.now(UTC)
                    job.summary_message = "Processing job cancelled before start."
                    return
                self._execute_job(
                    bg_session,
                    job=job,
                    file_ids=file_ids,
                    verified_hashes=verified_hashes,
                    actor=actor,
                    cancel_ev=cancel_ev,
                )
        finally:
            _JOB_CANCEL_EVENTS.pop(job_id, None)

    def _execute_job(
        self,
        session: Session,
        *,
        job: ProcessingJobModel,
        file_ids: list[str],
        verified_hashes: dict[str, str],
        actor: ActorContext,
        cancel_ev: threading.Event,
    ) -> None:
        wall_start = time.perf_counter()
        job.status = "RUNNING"
        job.started_at = datetime.now(UTC)
        session.commit()

        def is_cancelled() -> bool:
            if cancel_ev.is_set():
                return True
            flag = session.execute(
                select(ProcessingJobModel.cancel_requested).where(
                    ProcessingJobModel.id == job.id
                )
            ).scalar_one_or_none()
            return bool(flag)

        for fid in file_ids:
            if is_cancelled():
                job.status = "CANCELLED"
                job.completed_at = datetime.now(UTC)
                job.duration_ms = max(0, int((time.perf_counter() - wall_start) * 1000))
                job.summary_message = "Processing job cancelled by officer."
                self._audit.record(
                    session,
                    AuditEventInput(
                        event_type="PARSING_JOB_CANCELLED",
                        result="SUCCESS",
                        actor_id=actor.user_id,
                        actor_role=actor.role.value,
                        metadata={"case_id": job.case_id, "job_id": job.id},
                    ),
                )
                session.commit()
                return

            ev_file = session.execute(
                select(EvidenceFileModel).where(
                    EvidenceFileModel.id == fid,
                    EvidenceFileModel.case_id == job.case_id,
                )
            ).scalar_one()
            self._process_single_file(
                session,
                job=job,
                ev_file=ev_file,
                verified_sha256=verified_hashes[fid],
                actor=actor,
                cancel_check=is_cancelled,
            )

        elapsed_ms = max(0, int((time.perf_counter() - wall_start) * 1000))
        job.duration_ms = elapsed_ms
        job.completed_at = datetime.now(UTC)

        if is_cancelled():
            job.status = "CANCELLED"
            job.summary_message = "Processing job cancelled."
        elif job.failed_files == job.total_files and job.total_files > 0:
            job.status = "FAILED"
            job.summary_message = "All selected files failed processing."
        elif (
            job.failed_files > 0
            or job.rejected_rows > 0
            or job.needs_review_rows > 0
            or job.accepted_with_warnings_rows > 0
        ):
            job.status = "COMPLETED_WITH_WARNINGS"
            job.summary_message = (
                f"Processed {job.processed_files}/{job.total_files} file(s); "
                f"{job.accepted_rows} accepted, {job.rejected_rows} rejected, "
                f"{job.needs_review_rows} needs review."
            )
        else:
            job.status = "COMPLETED"
            job.summary_message = (
                f"Processed {job.processed_files} file(s), {job.accepted_rows} record(s) accepted."
            )

        self._audit.record(
            session,
            AuditEventInput(
                event_type="PARSING_JOB_COMPLETED",
                result="SUCCESS" if job.status != "FAILED" else "FAILURE",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": job.case_id,
                    "job_id": job.id,
                    "status": job.status,
                    "rows_read": job.total_rows_read,
                    "accepted": job.accepted_rows,
                    "rejected": job.rejected_rows,
                },
            ),
        )
        session.commit()

    def _process_single_file(
        self,
        session: Session,
        *,
        job: ProcessingJobModel,
        ev_file: EvidenceFileModel,
        verified_sha256: str,
        actor: ActorContext,
        cancel_check: object,
    ) -> None:
        f_start = time.perf_counter()
        category = EvidenceCategory(ev_file.detected_category)
        classification = EvidenceClassification(ev_file.classification)

        summary_row = ProcessingFileSummaryModel(
            id=str(uuid.uuid4()),
            job_id=job.id,
            case_id=job.case_id,
            evidence_file_id=ev_file.id,
            parser_name="unassigned",
            parser_version="0.0.0",
            status="RUNNING",
            integrity_verified_sha256=verified_sha256,
        )
        session.add(summary_row)
        session.flush()

        try:
            binding = self._registry.select_parser(
                file_category=category, classification=classification
            )
            summary_row.parser_name = binding.parser_name
            summary_row.parser_version = binding.parser_version

            self._audit.record(
                session,
                AuditEventInput(
                    event_type="PARSER_SELECTED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": job.case_id,
                        "job_id": job.id,
                        "evidence_file_id": ev_file.id,
                        "parser_name": binding.parser_name,
                    },
                ),
            )

            folder = self._require_active_folder(session, job.case_id, ev_file.folder_assignment_id)
            approved_root = Path(folder.folder_path_resolved)
            saved_map = self._latest_mapping(session, case_id=job.case_id, file_id=ev_file.id)

            provenance = make_provenance_context(
                case_id=job.case_id,
                evidence_file_id=ev_file.id,
                source_filename=ev_file.filename,
                source_relative_path=ev_file.relative_path,
                source_sha256=verified_sha256,
                parser_name=binding.parser_name,
                parser_version=binding.parser_version,
                job_id=job.id,
                processed_at=datetime.now(UTC),
            )

            candidates: list[ExtractedRowPayload] = []
            with self._file_access.open_readonly(approved_root, ev_file.relative_path) as (
                stream,
                size_bytes,
                _,
            ):
                validate_format_before_parse(
                    stream,
                    category=category,
                    signature_status=SignatureStatus(ev_file.signature_status),
                    file_size_bytes=size_bytes,
                    max_file_size_bytes=self._settings.evidence_max_file_size_bytes,
                    limits=self._limits(),
                )

                if binding.mode == "TABULAR":
                    candidates, map_id, map_ver = self._extract_tabular(
                        session,
                        reader=binding.reader,
                        stream=stream,
                        classification=classification,
                        saved_map=saved_map,
                        ev_file=ev_file,
                        cancel_check=cancel_check,  # type: ignore[arg-type]
                    )
                    summary_row.mapping_id = map_id
                    summary_row.mapping_version = map_ver
                elif binding.mode == "PDF_TEXT":
                    for page in binding.reader.iter_pages(stream, cancel_check=cancel_check):  # type: ignore[attr-defined]
                        if classification == EvidenceClassification.CAF:
                            candidates.extend(extract_caf_from_pdf(page))
                        elif classification == EvidenceClassification.BANK:
                            candidates.extend(extract_bank_from_pdf(page))
                elif binding.mode == "TEXT":
                    line_records = list(
                        binding.reader.iter_lines(  # type: ignore[attr-defined]
                            stream, limits=self._limits(), cancel_check=cancel_check
                        )
                    )
                    if classification == EvidenceClassification.CAF:
                        fake_page = PdfPageText(
                            page_number=1,
                            text="\n".join(lr.text for lr in line_records),
                        )
                        for cand in extract_caf_from_pdf(fake_page):
                            candidates.append(
                                replace(cand, source_row_number=1, source_page_number=None)
                            )
                    elif classification == EvidenceClassification.BANK:
                        for lr in line_records:
                            line_page = PdfPageText(page_number=1, text=lr.text)
                            for cand in extract_bank_from_pdf(line_page):
                                candidates.append(
                                    replace(
                                        cand,
                                        source_row_number=lr.line_number,
                                        source_page_number=None,
                                    )
                                )

            # Persist extracted & rejected records in bounded batches with provenance.
            orm_batch: list[object] = []
            for cand in candidates:
                summary_row.rows_read += 1
                if cand.outcome == ValidationOutcome.REJECTED:
                    summary_row.rejected_count += 1
                    orm_batch.append(self._make_rejected_row(provenance, cand))
                else:
                    if cand.outcome == ValidationOutcome.ACCEPTED:
                        summary_row.accepted_count += 1
                    elif cand.outcome == ValidationOutcome.ACCEPTED_WITH_WARNINGS:
                        summary_row.warning_count += 1
                    elif cand.outcome == ValidationOutcome.NEEDS_REVIEW:
                        summary_row.needs_review_count += 1
                    orm_batch.append(
                        self._make_category_row(classification, provenance, cand)
                    )

                if len(orm_batch) >= self._settings.parsing_batch_insert_size:
                    self._repo.insert_batch(
                        session, orm_batch, batch_size=self._settings.parsing_batch_insert_size
                    )
                    orm_batch.clear()

            if orm_batch:
                self._repo.insert_batch(
                    session, orm_batch, batch_size=self._settings.parsing_batch_insert_size
                )

            summary_row.duration_ms = max(0, int((time.perf_counter() - f_start) * 1000))
            if (
                summary_row.rejected_count > 0
                or summary_row.warning_count > 0
                or summary_row.needs_review_count > 0
            ):
                summary_row.status = "COMPLETED_WITH_WARNINGS"
                summary_row.message = (
                    f"Extracted {summary_row.accepted_count} accepted, "
                    f"{summary_row.warning_count} with warnings, "
                    f"{summary_row.needs_review_count} needs review, "
                    f"{summary_row.rejected_count} rejected."
                )
            else:
                summary_row.status = "COMPLETED"
                summary_row.message = f"Extracted {summary_row.accepted_count} record(s)."

            job.processed_files += 1
            job.total_rows_read += summary_row.rows_read
            job.accepted_rows += summary_row.accepted_count
            job.accepted_with_warnings_rows += summary_row.warning_count
            job.rejected_rows += summary_row.rejected_count
            job.needs_review_rows += summary_row.needs_review_count

            if summary_row.rejected_count > 0:
                self._audit.record(
                    session,
                    AuditEventInput(
                        event_type="RECORD_REJECTION_SUMMARY",
                        result="SUCCESS",
                        actor_id=actor.user_id,
                        actor_role=actor.role.value,
                        metadata={
                            "case_id": job.case_id,
                            "job_id": job.id,
                            "evidence_file_id": ev_file.id,
                            "rejected_count": summary_row.rejected_count,
                        },
                    ),
                )
            session.commit()

        except FormatRequiresOcrError as exc:
            summary_row.status = "REQUIRES_OCR"
            summary_row.duration_ms = max(0, int((time.perf_counter() - f_start) * 1000))
            summary_row.message = str(exc)[:512]
            job.processed_files += 1
            session.add(
                ProcessingWarningModel(
                    id=str(uuid.uuid4()),
                    case_id=job.case_id,
                    job_id=job.id,
                    evidence_file_id=ev_file.id,
                    warning_code="REQUIRES_OCR",
                    message=str(exc)[:512],
                    created_at=datetime.now(UTC),
                )
            )
            session.commit()
        except ParseCancelledError:
            summary_row.status = "CANCELLED"
            summary_row.duration_ms = max(0, int((time.perf_counter() - f_start) * 1000))
            summary_row.message = "File parsing cancelled."
            session.commit()
        except (FormatParseError, PathSecurityError, OSError, ValueError) as exc:
            summary_row.status = "FAILED"
            summary_row.duration_ms = max(0, int((time.perf_counter() - f_start) * 1000))
            summary_row.message = str(exc)[:512]
            job.failed_files += 1
            session.add(
                ProcessingWarningModel(
                    id=str(uuid.uuid4()),
                    case_id=job.case_id,
                    job_id=job.id,
                    evidence_file_id=ev_file.id,
                    warning_code="FILE_PARSE_FAILED",
                    message=str(exc)[:512],
                    created_at=datetime.now(UTC),
                )
            )
            session.commit()

    def _extract_tabular(
        self,
        session: Session,
        *,
        reader: object,
        stream: object,
        classification: EvidenceClassification,
        saved_map: ColumnMappingModel | None,
        ev_file: EvidenceFileModel,
        cancel_check: object,
    ) -> tuple[list[ExtractedRowPayload], str | None, int | None]:
        row_iter = reader.iter_rows(stream, limits=self._limits(), cancel_check=cancel_check)  # type: ignore[attr-defined]
        preamble: list[TabularRow] = []
        for row in row_iter:
            preamble.append(row)
            if len(preamble) >= 25:
                break

        if not preamble:
            raise FormatParseError("Tabular file contains no rows.")

        suggestion = detect_headers_and_suggest_mapping(preamble, category=classification)
        if saved_map is not None:
            header_idx = saved_map.header_row_index
            col_map: dict[str, str] = json.loads(saved_map.mappings_json)
            map_id: str | None = saved_map.id
            map_ver: int | None = saved_map.mapping_version
            header_row_obj = next((r for r in preamble if r.row_number == header_idx), None)
            headers = (
                [c.strip() or f"col_{i + 1}" for i, c in enumerate(header_row_obj.cells)]
                if header_row_obj is not None
                else suggestion.detected_headers
            )
        else:
            header_idx = suggestion.header_row_index
            headers = suggestion.detected_headers
            col_map = suggestion.suggested_mappings
            map_id = None
            map_ver = None

        extractor_fn = {
            EvidenceClassification.CDR: extract_cdr_from_row,
            EvidenceClassification.IPDR: extract_ipdr_from_row,
            EvidenceClassification.CAF: extract_caf_from_row,
            EvidenceClassification.BANK: extract_bank_from_row,
        }[classification]

        results: list[ExtractedRowPayload] = []

        def _consume(trow: TabularRow) -> None:
            if trow.row_number <= header_idx:
                return
            extracted = extractor_fn(trow, headers=headers, column_map=col_map)
            if extracted is not None:
                results.append(extracted)

        for trow in preamble:
            _consume(trow)
        for trow in row_iter:
            _consume(trow)

        return results, map_id, map_ver

    @staticmethod
    def _make_category_row(
        classification: EvidenceClassification,
        provenance: ProvenanceContext,
        cand: ExtractedRowPayload,
    ) -> object:
        common = build_common_record_kwargs(provenance, cand)
        nf = cand.normalized_fields
        if classification == EvidenceClassification.CDR:
            return ParsedCdrRecordModel(**common, **nf)
        if classification == EvidenceClassification.IPDR:
            return ParsedIpdrRecordModel(**common, **nf)
        if classification == EvidenceClassification.CAF:
            return ParsedCafRecordModel(**common, **nf)
        if classification == EvidenceClassification.BANK:
            return ParsedBankTransactionModel(**common, **nf)
        raise ValueError(f"Unsupported category: {classification}")

    @staticmethod
    def _make_rejected_row(
        provenance: ProvenanceContext, cand: ExtractedRowPayload
    ) -> RejectedRecordModel:
        return RejectedRecordModel(
            id=str(uuid.uuid4()),
            case_id=provenance.case_id,
            job_id=provenance.job_id,
            evidence_file_id=provenance.evidence_file_id,
            source_filename=provenance.source_filename[:255],
            source_relative_path=provenance.source_relative_path,
            source_row_number=cand.source_row_number,
            source_page_number=cand.source_page_number,
            parser_name=provenance.parser_name,
            parser_version=provenance.parser_version,
            source_sha256=provenance.source_sha256,
            processed_at=provenance.processed_at,
            outcome=cand.outcome.value,
            validation_rule=cand.validation_rule,
            reason=(cand.validation_notes or "Record rejected by validation rule.")[:512],
            raw_preview_json=json.dumps(cand.raw_preview, ensure_ascii=True, default=str)[:2048],
        )

    def cancel_job(
        self, session: Session, actor: ActorContext, *, case_id: str, job_id: str
    ) -> ProcessingJobDTO:
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        job = session.execute(
            select(ProcessingJobModel).where(
                ProcessingJobModel.id == job_id,
                ProcessingJobModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if job is None:
            raise NotFoundAppError(
                error_code="PROCESSING_JOB_NOT_FOUND",
                message="Authorized processing job was not found.",
            )
        if job.status in {"COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "CANCELLED"}:
            return self._repo.get_job_dto(session, case_id=case_row.id, job_id=job.id)  # type: ignore[return-value]

        job.cancel_requested = True
        ev = _JOB_CANCEL_EVENTS.get(job_id)
        if ev is not None:
            ev.set()
        if job.status == "QUEUED" and ev is None:
            job.status = "CANCELLED"
            job.completed_at = datetime.now(UTC)
            job.summary_message = "Processing job cancelled while queued."
        session.flush()
        self._audit.record(
            session,
            AuditEventInput(
                event_type="PARSING_JOB_CANCEL_REQUESTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "job_id": job.id},
            ),
        )
        return self._repo.get_job_dto(session, case_id=case_row.id, job_id=job.id)  # type: ignore[return-value]

    @staticmethod
    def recover_interrupted_jobs(session: Session) -> int:
        """Mark leftover QUEUED/RUNNING processing jobs as FAILED after process restart."""
        orphans = (
            session.execute(
                select(ProcessingJobModel).where(
                    ProcessingJobModel.status.in_(["QUEUED", "RUNNING"])
                )
            )
            .scalars()
            .all()
        )
        now = datetime.now(UTC)
        for row in orphans:
            row.status = "FAILED"
            row.completed_at = now
            row.summary_message = "Processing job was interrupted by application restart."
        session.flush()
        return len(orphans)

    @staticmethod
    def _latest_mapping(
        session: Session, *, case_id: str, file_id: str
    ) -> ColumnMappingModel | None:
        return session.execute(
            select(ColumnMappingModel)
            .where(
                ColumnMappingModel.case_id == case_id,
                ColumnMappingModel.evidence_file_id == file_id,
            )
            .order_by(desc(ColumnMappingModel.mapping_version))
            .limit(1)
        ).scalar_one_or_none()

    @staticmethod
    def _require_active_folder(
        session: Session, case_id: str, folder_id: str
    ) -> EvidenceFolderAssignmentModel:
        folder = session.execute(
            select(EvidenceFolderAssignmentModel).where(
                EvidenceFolderAssignmentModel.id == folder_id,
                EvidenceFolderAssignmentModel.case_id == case_id,
            )
        ).scalar_one_or_none()
        if folder is None or folder.assignment_status != "ACTIVE":
            raise ConflictAppError(
                error_code="FOLDER_SUPERSEDED",
                message="Evidence file belongs to a superseded or missing folder assignment.",
            )
        return folder
