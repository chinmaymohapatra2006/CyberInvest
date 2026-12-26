"""Local Offline OCR orchestration service (verification, isolation, retry & review)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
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
from app.database.ocr_models import (
    OcrEngineConfigModel,
    OcrJobModel,
    OcrLanguageConfigModel,
    OcrPageResultModel,
    OcrProcessingWarningModel,
    OcrReviewedVersionModel,
)
from app.evidence import (
    IntegrityVerificationService,
    PathSecurityError,
    SafeFileAccessService,
)
from app.exceptions import (
    ConflictAppError,
    NotFoundAppError,
    RateLimitAppError,
    ValidationAppError,
)
from app.ocr.contracts import (
    OCR_OUTPUT_LABEL,
    OcrCancelledError,
    OcrDependencyError,
    OcrEngineProtocol,
    OcrExecutionError,
    OcrUnsupportedFormatError,
    PreprocessingOptions,
)
from app.ocr.language_packs import require_language_available
from app.ocr.preprocessing import preprocess_working_image
from app.ocr.renderer import (
    SUPPORTED_IMAGE_EXTENSIONS,
    inspect_pdf_page_count,
    iter_pdf_page_images,
    load_safe_image,
)
from app.ocr.repository import OcrRepository
from app.ocr.tesseract_adapter import TesseractOcrEngine
from app.ocr.workspace import OcrTempWorkspace
from app.schemas.evidence import (
    EvidenceCategory,
    EvidenceClassification,
    IntegrityStatus,
    SignatureStatus,
)
from app.schemas.ocr import (
    OcrCandidateFileDTO,
    OcrCapabilitiesResponse,
    OcrJobDTO,
    OcrJobStartRequest,
    OcrLanguageOptionDTO,
    OcrPageResultDTO,
    OcrPageReviewRequest,
    OcrReviewedVersionDTO,
)
from app.security import ActorContext, AuthorizationService, Permission

_OCR_JOB_LOCK = threading.Lock()
_OCR_CANCEL_EVENTS: dict[str, threading.Event] = {}


class OcrJobManager:
    """Coordinates offline OCR jobs, integrity re-checks, page review, and case isolation."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        engine: OcrEngineProtocol | None = None,
        case_authz: CaseAuthorizationService | None = None,
        authz_service: AuthorizationService | None = None,
        audit_service: AuditService | None = None,
        file_access: SafeFileAccessService | None = None,
    ) -> None:
        self._settings = settings
        self._engine: OcrEngineProtocol = engine or TesseractOcrEngine(settings)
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
        self._repo = OcrRepository()

    def get_capabilities(
        self, session: Session, actor: ActorContext
    ) -> OcrCapabilitiesResponse:
        """Inspect host OCR availability and persist capability snapshot safely."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS)
        snap = self._engine.probe_capabilities(
            low_confidence_threshold=self._settings.ocr_low_confidence_threshold
        )
        now = datetime.now(UTC)

        eng_row = session.execute(
            select(OcrEngineConfigModel).where(OcrEngineConfigModel.engine_name == snap.engine_name)
        ).scalar_one_or_none()
        if eng_row is None:
            session.add(
                OcrEngineConfigModel(
                    id=str(uuid.uuid4()),
                    engine_name=snap.engine_name,
                    engine_version=snap.engine_version,
                    is_available=snap.engine_available,
                    license_name=snap.license_name,
                    low_confidence_threshold=snap.low_confidence_threshold,
                    default_dpi=self._settings.ocr_pdf_render_dpi,
                    checked_at=now,
                )
            )
        else:
            eng_row.engine_version = snap.engine_version
            eng_row.is_available = snap.engine_available
            eng_row.low_confidence_threshold = snap.low_confidence_threshold
            eng_row.default_dpi = self._settings.ocr_pdf_render_dpi
            eng_row.checked_at = now

        for lang in snap.languages:
            lrow = session.execute(
                select(OcrLanguageConfigModel).where(
                    OcrLanguageConfigModel.language_code == lang.code
                )
            ).scalar_one_or_none()
            if lrow is None:
                session.add(
                    OcrLanguageConfigModel(
                        id=str(uuid.uuid4()),
                        language_code=lang.code,
                        display_name=lang.display_name,
                        is_available=lang.available,
                        status_detail=lang.detail[:512],
                        checked_at=now,
                    )
                )
            else:
                lrow.is_available = lang.available
                lrow.status_detail = lang.detail[:512]
                lrow.checked_at = now
        session.flush()

        return OcrCapabilitiesResponse(
            engine_name=snap.engine_name,
            engine_available=snap.engine_available,
            engine_version=snap.engine_version,
            license_name=snap.license_name,
            installed_packs=list(snap.installed_packs),
            languages=[
                OcrLanguageOptionDTO(
                    code=item.code,
                    display_name=item.display_name,
                    available=item.available,
                    missing_packs=list(item.missing_packs),
                    detail=item.detail,
                )
                for item in snap.languages
            ],
            low_confidence_threshold=snap.low_confidence_threshold,
            install_guidance=snap.install_guidance,
        )

    def list_candidates(
        self, session: Session, actor: ActorContext, *, case_id: str
    ) -> list[OcrCandidateFileDTO]:
        """List case files flagged NEEDS_OCR alongside supported status."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        files = (
            session.execute(
                select(EvidenceFileModel)
                .where(EvidenceFileModel.case_id == case_row.id)
                .order_by(EvidenceFileModel.filename)
            )
            .scalars()
            .all()
        )
        selected_ids = set(
            session.execute(
                select(EvidenceSelectionModel.evidence_file_id).where(
                    EvidenceSelectionModel.case_id == case_row.id,
                    EvidenceSelectionModel.is_selected.is_(True),
                )
            )
            .scalars()
            .all()
        )

        candidates: list[OcrCandidateFileDTO] = []
        for f in files:
            cat = EvidenceCategory(f.detected_category)
            ext = (f.file_extension or "").lower()
            if cat == EvidenceCategory.IMAGE:
                if ext in SUPPORTED_IMAGE_EXTENSIONS:
                    hint = "NEEDS_OCR"
                    supported = True
                    reason = "Image file requires local OCR for text extraction."
                else:
                    hint = "NOT_APPLICABLE"
                    supported = False
                    reason = f"Image extension '{ext}' is not supported by local OCR policy."
            elif cat == EvidenceCategory.PDF:
                if f.pdf_text_capability == "LIKELY_TEXT_BASED":
                    hint = "OCR_OPTIONAL"
                    supported = True
                    reason = (
                        "PDF has text markers; OCR may still be run explicitly for embedded images."
                    )
                else:
                    hint = "NEEDS_OCR"
                    supported = True
                    reason = "PDF appears scanned or lacks embedded text markers."
            else:
                hint = "NOT_APPLICABLE"
                supported = False
                reason = f"Structured format ({cat.value}) does not use OCR."

            candidates.append(
                OcrCandidateFileDTO(
                    evidence_file_id=f.id,
                    filename=f.filename,
                    relative_path=f.relative_path,
                    detected_category=cat,
                    classification=EvidenceClassification(f.classification),
                    pdf_text_capability=f.pdf_text_capability,
                    integrity_status=IntegrityStatus(f.integrity_status),
                    is_selected=f.id in selected_ids,
                    ocr_status_hint=hint,  # type: ignore[arg-type]
                    reason=reason,
                    supported_for_ocr=supported,
                )
            )
        return candidates

    def start_ocr_job(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        payload: OcrJobStartRequest,
        db_manager: DatabaseManager,
    ) -> OcrJobDTO:
        """Verify permissions, selection, confirmation, language pack, and SHA-256 before OCR."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        if not self._settings.ocr_enabled:
            raise ValidationAppError("Local OCR is disabled in application configuration.")
        if not payload.confirm_ocr:
            raise ValidationAppError(
                "Explicit OCR confirmation (confirm_ocr=true) is required before running OCR."
            )

        # Verify offline engine & exact language pack availability without silent fallback.
        snap = self._engine.probe_capabilities(
            low_confidence_threshold=self._settings.ocr_low_confidence_threshold
        )
        try:
            require_language_available(snap, payload.languages)
        except OcrDependencyError as exc:
            raise ValidationAppError(str(exc)) from exc

        unique_ids = list(dict.fromkeys(payload.evidence_file_ids))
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

        selected_rows = set(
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
        if len(selected_rows) != len(unique_ids):
            raise ConflictAppError(
                error_code="EVIDENCE_NOT_SELECTED",
                message="All files must be explicitly selected in inventory before initiating OCR.",
            )

        # Mandatory pre-OCR SHA-256 baseline verification for every requested file!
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
                        f"OCR blocked: '{checked_file.filename}' integrity check returned "
                        f"{checked_file.integrity_status}."
                    ),
                )
            verified_hashes[checked_file.id] = obs.hash_value

        pre_opts = PreprocessingOptions(
            grayscale=payload.preprocessing.grayscale,
            auto_contrast=payload.preprocessing.auto_contrast,
            denoise=payload.preprocessing.denoise,
            binarize=payload.preprocessing.binarize,
            rotate_degrees=payload.preprocessing.rotate_degrees,
        )

        with _OCR_JOB_LOCK:
            active_count = session.execute(
                select(func.count(OcrJobModel.id)).where(
                    OcrJobModel.status.in_(["QUEUED", "RUNNING"])
                )
            ).scalar_one()
            if int(active_count) >= self._settings.ocr_max_concurrent_jobs:
                raise RateLimitAppError(
                    message="Maximum concurrent local OCR jobs reached. Wait for active jobs."
                )

            now = datetime.now(UTC)
            job_id = str(uuid.uuid4())
            job = OcrJobModel(
                id=job_id,
                case_id=case_row.id,
                initiated_by_id=actor.user_id,
                status="QUEUED",
                ocr_engine_name=snap.engine_name,
                ocr_engine_version=snap.engine_version or "unknown",
                requested_languages=payload.languages,
                low_confidence_threshold=self._settings.ocr_low_confidence_threshold,
                preprocessing_options_json=json.dumps(pre_opts.active_labels()),
                requested_file_ids_json=json.dumps(unique_ids),
                total_files=len(files),
                created_at=now,
                summary_message="Local OCR job queued after SHA-256 verification.",
            )
            session.add(job)
            session.flush()

            self._audit.record(
                session,
                AuditEventInput(
                    event_type="OCR_INITIATED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "job_id": job_id,
                        "file_count": len(files),
                        "languages": payload.languages,
                    },
                ),
            )
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="OCR_CONFIRMED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "job_id": job_id,
                        "confirm_ocr": True,
                    },
                ),
            )
            session.commit()

            cancel_ev = threading.Event()
            _OCR_CANCEL_EVENTS[job_id] = cancel_ev

        if payload.run_async:
            worker = threading.Thread(
                target=self._run_job_background,
                args=(db_manager, case_row.id, job_id, unique_ids, pre_opts, actor, cancel_ev),
                daemon=True,
                name=f"cyberinvest-ocr-{job_id[:8]}",
            )
            worker.start()
        else:
            self._execute_job(
                session,
                case_id=case_row.id,
                job_id=job_id,
                file_ids=unique_ids,
                verified_hashes=verified_hashes,
                pre_opts=pre_opts,
                actor=actor,
                cancel_ev=cancel_ev,
                is_retry=False,
            )

        dto = self._repo.get_job_dto(session, case_id=case_row.id, job_id=job_id)
        assert dto is not None
        return dto

    def retry_ocr_job(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        job_id: str,
        db_manager: DatabaseManager,
        run_async: bool = False,
    ) -> OcrJobDTO:
        """Safely retry failed/cancelled pages in an existing OCR job without duplicating pages."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        job = session.execute(
            select(OcrJobModel).where(OcrJobModel.id == job_id, OcrJobModel.case_id == case_row.id)
        ).scalar_one_or_none()
        if job is None:
            raise NotFoundAppError(
                error_code="OCR_JOB_NOT_FOUND", message="Authorized OCR job was not found."
            )
        if job.status in {"QUEUED", "RUNNING"}:
            raise ConflictAppError(
                error_code="OCR_JOB_ACTIVE", message="Cannot retry while OCR job is still running."
            )
        if job.status == "COMPLETED":
            dto = self._repo.get_job_dto(session, case_id=case_row.id, job_id=job.id)
            assert dto is not None
            return dto

        file_ids: list[str] = json.loads(job.requested_file_ids_json)
        verified_hashes: dict[str, str] = {}
        for fid in file_ids:
            checked_file, obs = self._integrity.verify_file_integrity(
                session, actor, case_id=case_row.id, file_id=fid
            )
            if (
                checked_file.integrity_status != IntegrityStatus.MATCH.value
                or obs.hash_value is None
            ):
                session.commit()
                raise ConflictAppError(
                    error_code="EVIDENCE_INTEGRITY_MISMATCH",
                    message=(
                        f"Retry blocked: '{checked_file.filename}' integrity returned "
                        f"{checked_file.integrity_status}."
                    ),
                )
            verified_hashes[fid] = obs.hash_value

        pre_labels: list[str] = json.loads(job.preprocessing_options_json)
        rot = 0
        for lbl in pre_labels:
            if lbl.startswith("rotate_"):
                try:
                    val = int(lbl.split("_", 1)[1])
                    if val in (90, 180, 270):
                        rot = val
                except ValueError:
                    pass
        pre_opts = PreprocessingOptions(
            grayscale="grayscale" in pre_labels,
            auto_contrast="auto_contrast" in pre_labels,
            denoise="median_denoise" in pre_labels,
            binarize="threshold_binarize" in pre_labels,
            rotate_degrees=rot,  # type: ignore[arg-type]
        )

        # Remove failed/cancelled page stubs so retry replaces only incomplete pages.
        stale_pages = (
            session.execute(
                select(OcrPageResultModel).where(
                    OcrPageResultModel.case_id == case_row.id,
                    OcrPageResultModel.job_id == job.id,
                    OcrPageResultModel.processing_status != "COMPLETED",
                )
            )
            .scalars()
            .all()
        )
        for sp in stale_pages:
            session.delete(sp)

        job.cancel_requested = False
        job.status = "QUEUED"
        job.failed_files = 0
        job.failed_pages = 0
        session.commit()

        cancel_ev = threading.Event()
        _OCR_CANCEL_EVENTS[job.id] = cancel_ev

        if run_async:
            worker = threading.Thread(
                target=self._run_job_background,
                args=(db_manager, case_row.id, job.id, file_ids, pre_opts, actor, cancel_ev, True),
                daemon=True,
                name=f"cyberinvest-ocr-retry-{job.id[:8]}",
            )
            worker.start()
        else:
            self._execute_job(
                session,
                case_id=case_row.id,
                job_id=job.id,
                file_ids=file_ids,
                verified_hashes=verified_hashes,
                pre_opts=pre_opts,
                actor=actor,
                cancel_ev=cancel_ev,
                is_retry=True,
            )

        dto = self._repo.get_job_dto(session, case_id=case_row.id, job_id=job.id)
        assert dto is not None
        return dto

    def _run_job_background(
        self,
        db_manager: DatabaseManager,
        case_id: str,
        job_id: str,
        file_ids: list[str],
        pre_opts: PreprocessingOptions,
        actor: ActorContext,
        cancel_ev: threading.Event,
        is_retry: bool = False,
    ) -> None:
        with db_manager.session_scope() as bg_session:
            verified: dict[str, str] = {}
            for fid in file_ids:
                f_row = bg_session.execute(
                    select(EvidenceFileModel).where(
                        EvidenceFileModel.id == fid, EvidenceFileModel.case_id == case_id
                    )
                ).scalar_one_or_none()
                if f_row and f_row.baseline_sha256:
                    verified[fid] = f_row.baseline_sha256
            self._execute_job(
                bg_session,
                case_id=case_id,
                job_id=job_id,
                file_ids=file_ids,
                verified_hashes=verified,
                pre_opts=pre_opts,
                actor=actor,
                cancel_ev=cancel_ev,
                is_retry=is_retry,
            )

    def _execute_job(
        self,
        session: Session,
        *,
        case_id: str,
        job_id: str,
        file_ids: list[str],
        verified_hashes: dict[str, str],
        pre_opts: PreprocessingOptions,
        actor: ActorContext,
        cancel_ev: threading.Event,
        is_retry: bool,
    ) -> None:
        t0 = time.perf_counter()
        job = session.get(OcrJobModel, job_id)
        if job is None:
            _OCR_CANCEL_EVENTS.pop(job_id, None)
            return

        if cancel_ev.is_set() or job.cancel_requested:
            job.status = "CANCELLED"
            job.completed_at = datetime.now(UTC)
            job.summary_message = "OCR job cancelled before execution."
            session.commit()
            _OCR_CANCEL_EVENTS.pop(job_id, None)
            return

        job.status = "RUNNING"
        job.started_at = job.started_at or datetime.now(UTC)
        if not is_retry:
            job.processed_files = 0
            job.failed_files = 0
            job.total_pages = 0
            job.processed_pages = 0
            job.low_confidence_pages = 0
            job.failed_pages = 0
        else:
            job.processed_files = 0

        self._audit.record(
            session,
            AuditEventInput(
                event_type="OCR_JOB_STARTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_id, "job_id": job.id, "is_retry": is_retry},
            ),
        )
        session.commit()

        def is_cancelled() -> bool:
            if cancel_ev.is_set():
                return True
            ref = session.execute(
                select(OcrJobModel.cancel_requested).where(OcrJobModel.id == job_id)
            ).scalar_one_or_none()
            return bool(ref)

        with OcrTempWorkspace(base_dir=self._settings.ocr_temp_dir) as workspace:
            for fid in file_ids:
                if is_cancelled():
                    break
                ev_file = session.execute(
                    select(EvidenceFileModel).where(
                        EvidenceFileModel.id == fid, EvidenceFileModel.case_id == case_id
                    )
                ).scalar_one_or_none()
                if ev_file is None:
                    job.failed_files += 1
                    continue
                self._process_file(
                    session,
                    job=job,
                    ev_file=ev_file,
                    verified_sha256=verified_hashes.get(fid, ""),
                    pre_opts=pre_opts,
                    workspace=workspace,
                    actor=actor,
                    cancel_check=is_cancelled,
                )

        job.duration_ms = max(0, int((time.perf_counter() - t0) * 1000))
        job.completed_at = datetime.now(UTC)

        if is_cancelled():
            job.status = "CANCELLED"
            job.summary_message = "OCR job cancelled."
            ev_type, ev_res = "OCR_JOB_CANCELLED", "SUCCESS"
        elif job.failed_files == job.total_files and job.total_files > 0:
            job.status = "FAILED"
            job.summary_message = "All selected files failed local OCR processing."
            ev_type, ev_res = "OCR_JOB_FAILED", "FAILURE"
        elif job.failed_files > 0 or job.failed_pages > 0 or job.low_confidence_pages > 0:
            job.status = "COMPLETED_WITH_WARNINGS"
            job.summary_message = (
                f"OCR processed {job.processed_pages} page(s); "
                f"{job.low_confidence_pages} low-confidence page(s) flagged for review, "
                f"{job.failed_pages} failed page(s)."
            )
            ev_type, ev_res = "OCR_JOB_COMPLETED", "SUCCESS"
        else:
            job.status = "COMPLETED"
            job.summary_message = (
                f"OCR processed {job.processed_pages} page(s) cleanly."
            )
            ev_type, ev_res = "OCR_JOB_COMPLETED", "SUCCESS"

        self._audit.record(
            session,
            AuditEventInput(
                event_type=ev_type,
                result=ev_res,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": job.case_id,
                    "job_id": job.id,
                    "status": job.status,
                    "processed_pages": job.processed_pages,
                    "low_confidence_pages": job.low_confidence_pages,
                    "failed_pages": job.failed_pages,
                },
            ),
        )
        session.commit()
        _OCR_CANCEL_EVENTS.pop(job_id, None)

    def _process_file(
        self,
        session: Session,
        *,
        job: OcrJobModel,
        ev_file: EvidenceFileModel,
        verified_sha256: str,
        pre_opts: PreprocessingOptions,
        workspace: OcrTempWorkspace,
        actor: ActorContext,
        cancel_check: object,
    ) -> None:
        folder = session.execute(
            select(EvidenceFolderAssignmentModel).where(
                EvidenceFolderAssignmentModel.id == ev_file.folder_assignment_id,
                EvidenceFolderAssignmentModel.case_id == ev_file.case_id,
            )
        ).scalar_one_or_none()
        if folder is None or folder.assignment_status != "ACTIVE":
            job.failed_files += 1
            self._add_warning(
                session,
                job=job,
                file_id=ev_file.id,
                page_number=None,
                code="FOLDER_SUPERSEDED",
                message="Evidence file belongs to a superseded folder assignment.",
            )
            session.commit()
            return

        if not verified_sha256 or ev_file.baseline_sha256 != verified_sha256:
            job.failed_files += 1
            self._add_warning(
                session,
                job=job,
                file_id=ev_file.id,
                page_number=None,
                code="SHA256_MISMATCH",
                message="Pre-OCR SHA-256 baseline check failed.",
            )
            session.commit()
            return

        # Track existing completed pages in this job to keep retry idempotent.
        existing_done_pages = set(
            session.execute(
                select(OcrPageResultModel.page_number).where(
                    OcrPageResultModel.case_id == job.case_id,
                    OcrPageResultModel.job_id == job.id,
                    OcrPageResultModel.evidence_file_id == ev_file.id,
                    OcrPageResultModel.processing_status == "COMPLETED",
                )
            )
            .scalars()
            .all()
        )

        category = EvidenceCategory(ev_file.detected_category)
        sig_status = SignatureStatus(ev_file.signature_status)

        try:
            with self._file_access.open_readonly(
                Path(folder.folder_path_resolved), ev_file.relative_path
            ) as (stream, _, _):
                if category == EvidenceCategory.IMAGE:
                    img = load_safe_image(
                        stream,
                        filename=ev_file.filename,
                        category=category,
                        signature_status=sig_status,
                        max_pixels=self._settings.ocr_max_image_pixels,
                    )
                    if 1 not in existing_done_pages:
                        job.total_pages += 1
                        self._ocr_single_page(
                            session,
                            job=job,
                            ev_file=ev_file,
                            verified_sha256=verified_sha256,
                            page_number=1,
                            image=img,
                            pre_opts=pre_opts,
                            workspace=workspace,
                            actor=actor,
                        )
                    job.processed_files += 1
                elif category == EvidenceCategory.PDF:
                    if sig_status == SignatureStatus.MISMATCH:
                        raise OcrExecutionError(
                            "PDF signature mismatch detected; OCR blocked for safety."
                        )
                    count = inspect_pdf_page_count(
                        stream, max_pages=self._settings.ocr_max_pdf_pages
                    )
                    # Only add uncounted pages during initial run.
                    if not existing_done_pages:
                        job.total_pages += count
                    for page_no, page_item in iter_pdf_page_images(
                        stream,
                        dpi=self._settings.ocr_pdf_render_dpi,
                        max_pages=self._settings.ocr_max_pdf_pages,
                        max_pixels=self._settings.ocr_max_image_pixels,
                        cancel_check=cancel_check,  # type: ignore[arg-type]
                    ):
                        if page_no in existing_done_pages:
                            continue
                        if isinstance(page_item, Exception):
                            self._record_page_failure(
                                session,
                                job=job,
                                ev_file=ev_file,
                                verified_sha256=verified_sha256,
                                page_number=page_no,
                                err_msg=str(page_item),
                                status="FAILED",
                                actor=actor,
                            )
                            continue
                        self._ocr_single_page(
                            session,
                            job=job,
                            ev_file=ev_file,
                            verified_sha256=verified_sha256,
                            page_number=page_no,
                            image=page_item,
                            pre_opts=pre_opts,
                            workspace=workspace,
                            actor=actor,
                        )
                    job.processed_files += 1
                else:
                    raise OcrUnsupportedFormatError(
                        f"Format '{ev_file.detected_category}' is unsupported for local OCR."
                    )
                session.commit()
        except OcrCancelledError:
            session.commit()
        except (
            OcrUnsupportedFormatError,
            OcrExecutionError,
            OcrDependencyError,
            PathSecurityError,
            OSError,
            ValueError,
        ) as exc:
            job.failed_files += 1
            p_status = "UNSUPPORTED" if isinstance(exc, OcrUnsupportedFormatError) else "FAILED"
            if not existing_done_pages:
                job.total_pages += 1
                self._record_page_failure(
                    session,
                    job=job,
                    ev_file=ev_file,
                    verified_sha256=verified_sha256,
                    page_number=1,
                    err_msg=str(exc),
                    status=p_status,
                    actor=actor,
                )
            else:
                self._add_warning(
                    session,
                    job=job,
                    file_id=ev_file.id,
                    page_number=None,
                    code="OCR_FILE_FAILED",
                    message=str(exc)[:512],
                )
            session.commit()

    def _ocr_single_page(
        self,
        session: Session,
        *,
        job: OcrJobModel,
        ev_file: EvidenceFileModel,
        verified_sha256: str,
        page_number: int,
        image: object,
        pre_opts: PreprocessingOptions,
        workspace: OcrTempWorkspace,
        actor: ActorContext,
    ) -> None:
        from PIL import Image

        assert isinstance(image, Image.Image)
        temp_img_path = workspace.make_temp_image_path(page_number)
        try:
            working_img, applied_ops = preprocess_working_image(image, pre_opts)
            working_img.save(temp_img_path, format="PNG")
            extraction = self._engine.extract_page(
                temp_img_path,
                language_spec=job.requested_languages,
                timeout_seconds=self._settings.ocr_page_timeout_seconds,
            )
            conf = extraction.confidence_score
            is_low = conf is None or conf < job.low_confidence_threshold
            warn_parts = list(extraction.warnings)
            if is_low:
                warn_parts.append(
                    f"Page confidence ({conf if conf is not None else 'N/A'}) "
                    f"is below threshold ({job.low_confidence_threshold}); "
                    "explicit IO review required."
                )
            review_state = "PENDING_REVIEW" if is_low else "UNREVIEWED"

            page_row = OcrPageResultModel(
                id=str(uuid.uuid4()),
                case_id=job.case_id,
                job_id=job.id,
                evidence_file_id=ev_file.id,
                source_filename=ev_file.filename[:255],
                source_relative_path=ev_file.relative_path,
                source_sha256=verified_sha256,
                page_number=page_number,
                ocr_engine_name=extraction.engine_name,
                ocr_engine_version=extraction.engine_version,
                language_config=extraction.language_config,
                preprocessing_applied_json=json.dumps(applied_ops),
                output_label=OCR_OUTPUT_LABEL,
                extracted_text=extraction.extracted_text,
                confidence_score=conf,
                is_low_confidence=is_low,
                processing_status="COMPLETED",
                warning_detail="; ".join(warn_parts)[:512] if warn_parts else None,
                error_detail=None,
                duration_ms=extraction.duration_ms,
                processed_at=datetime.now(UTC),
                review_status=review_state,
            )
            session.add(page_row)
            job.processed_pages += 1
            if is_low:
                job.low_confidence_pages += 1
                self._add_warning(
                    session,
                    job=job,
                    file_id=ev_file.id,
                    page_number=page_number,
                    code="LOW_CONFIDENCE_OCR",
                    message=(
                        f"Page {page_number} confidence ({conf if conf is not None else 'N/A'}) "
                        f"< {job.low_confidence_threshold}; flagged PENDING_REVIEW."
                    ),
                )
                self._audit.record(
                    session,
                    AuditEventInput(
                        event_type="OCR_LOW_CONFIDENCE_DETECTED",
                        result="SUCCESS",
                        actor_id=actor.user_id,
                        actor_role=actor.role.value,
                        metadata={
                            "case_id": job.case_id,
                            "job_id": job.id,
                            "evidence_file_id": ev_file.id,
                            "page_number": page_number,
                            "confidence_score": conf,
                        },
                    ),
                )
            session.flush()
        except (OcrExecutionError, OcrDependencyError, OSError, ValueError) as exc:
            self._record_page_failure(
                session,
                job=job,
                ev_file=ev_file,
                verified_sha256=verified_sha256,
                page_number=page_number,
                err_msg=str(exc),
                status="FAILED",
                actor=actor,
            )
        finally:
            if temp_img_path.exists():
                temp_img_path.unlink(missing_ok=True)

    def _record_page_failure(
        self,
        session: Session,
        *,
        job: OcrJobModel,
        ev_file: EvidenceFileModel,
        verified_sha256: str,
        page_number: int,
        err_msg: str,
        status: str,
        actor: ActorContext,
    ) -> None:
        job.failed_pages += 1
        session.add(
            OcrPageResultModel(
                id=str(uuid.uuid4()),
                case_id=job.case_id,
                job_id=job.id,
                evidence_file_id=ev_file.id,
                source_filename=ev_file.filename[:255],
                source_relative_path=ev_file.relative_path,
                source_sha256=verified_sha256 or (ev_file.baseline_sha256 or ("0" * 64)),
                page_number=page_number,
                ocr_engine_name=job.ocr_engine_name,
                ocr_engine_version=job.ocr_engine_version,
                language_config=job.requested_languages,
                preprocessing_applied_json="[]",
                output_label=OCR_OUTPUT_LABEL,
                extracted_text="",
                confidence_score=None,
                is_low_confidence=True,
                processing_status=status,
                warning_detail=None,
                error_detail=err_msg[:512],
                duration_ms=0,
                processed_at=datetime.now(UTC),
                review_status="PENDING_REVIEW",
            )
        )
        self._add_warning(
            session,
            job=job,
            file_id=ev_file.id,
            page_number=page_number,
            code="OCR_PAGE_FAILED",
            message=err_msg[:512],
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="OCR_PAGE_FAILED",
                result="FAILURE",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": job.case_id,
                    "job_id": job.id,
                    "evidence_file_id": ev_file.id,
                    "page_number": page_number,
                },
            ),
        )
        session.flush()

    def _add_warning(
        self,
        session: Session,
        *,
        job: OcrJobModel,
        file_id: str,
        page_number: int | None,
        code: str,
        message: str,
    ) -> None:
        session.add(
            OcrProcessingWarningModel(
                id=str(uuid.uuid4()),
                case_id=job.case_id,
                job_id=job.id,
                evidence_file_id=file_id,
                page_number=page_number,
                warning_code=code,
                message=message[:512],
                created_at=datetime.now(UTC),
            )
        )

    def review_page(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        page_id: str,
        payload: OcrPageReviewRequest,
    ) -> OcrPageResultDTO:
        """Record IO review/correction as an immutable version without overwriting original OCR."""
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        page_row = session.execute(
            select(OcrPageResultModel).where(
                OcrPageResultModel.id == page_id,
                OcrPageResultModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if page_row is None:
            raise NotFoundAppError(
                error_code="OCR_PAGE_NOT_FOUND", message="Authorized OCR page result was not found."
            )

        if payload.decision == "CORRECTED" and (
            payload.reviewed_text is None or not payload.reviewed_text.strip()
        ):
            raise ValidationAppError("CORRECTED decision requires non-empty reviewed_text.")

        latest_ver = session.execute(
            select(func.max(OcrReviewedVersionModel.version_number)).where(
                OcrReviewedVersionModel.case_id == case_row.id,
                OcrReviewedVersionModel.ocr_page_result_id == page_row.id,
            )
        ).scalar_one_or_none()
        next_ver = int(latest_ver or 0) + 1
        now = datetime.now(UTC)

        effective_text = (
            payload.reviewed_text
            if payload.reviewed_text is not None
            else page_row.extracted_text
        )
        ver_row = OcrReviewedVersionModel(
            id=str(uuid.uuid4()),
            case_id=case_row.id,
            ocr_page_result_id=page_row.id,
            version_number=next_ver,
            decision=payload.decision,
            reviewed_text=effective_text,
            review_notes=payload.review_notes,
            original_confidence_score=page_row.confidence_score,
            created_by_id=actor.user_id,
            created_at=now,
        )
        session.add(ver_row)

        # Preserve original extracted_text and confidence_score untouched; update review state only.
        page_row.review_status = "REJECTED" if payload.decision == "REJECTED" else "ACCEPTED"
        page_row.reviewed_by_id = actor.user_id
        page_row.reviewed_at = now
        page_row.review_notes = payload.review_notes
        session.flush()

        audit_meta = {
            "case_id": case_row.id,
            "ocr_page_result_id": page_row.id,
            "evidence_file_id": page_row.evidence_file_id,
            "page_number": page_row.page_number,
            "version_number": next_ver,
            "decision": payload.decision,
        }
        self._audit.record(
            session,
            AuditEventInput(
                event_type="OCR_PAGE_REVIEWED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata=audit_meta,
            ),
        )
        decision_ev = (
            "OCR_PAGE_REJECTED"
            if payload.decision == "REJECTED"
            else (
                "OCR_REVIEWED_VERSION_CREATED"
                if payload.decision == "CORRECTED"
                else "OCR_PAGE_ACCEPTED"
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type=decision_ev,
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata=audit_meta,
            ),
        )
        session.commit()
        dto = self._repo.get_page_dto(session, case_id=case_row.id, page_id=page_row.id)
        assert dto is not None
        return dto

    def list_page_versions(
        self, session: Session, actor: ActorContext, *, case_id: str, page_id: str
    ) -> list[OcrReviewedVersionDTO]:
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        exists = session.execute(
            select(OcrPageResultModel.id).where(
                OcrPageResultModel.id == page_id,
                OcrPageResultModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if exists is None:
            raise NotFoundAppError(
                error_code="OCR_PAGE_NOT_FOUND", message="Authorized OCR page result was not found."
            )
        return self._repo.list_reviewed_versions(session, case_id=case_row.id, page_id=page_id)

    def cancel_job(
        self, session: Session, actor: ActorContext, *, case_id: str, job_id: str
    ) -> OcrJobDTO:
        self._authz.authorize(session, actor, Permission.EVIDENCE_PROCESS, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        job = session.execute(
            select(OcrJobModel).where(OcrJobModel.id == job_id, OcrJobModel.case_id == case_row.id)
        ).scalar_one_or_none()
        if job is None:
            raise NotFoundAppError(
                error_code="OCR_JOB_NOT_FOUND", message="Authorized OCR job was not found."
            )
        if job.status in {"COMPLETED", "COMPLETED_WITH_WARNINGS", "FAILED", "CANCELLED"}:
            return self._repo.get_job_dto(session, case_id=case_row.id, job_id=job.id)  # type: ignore[return-value]

        job.cancel_requested = True
        ev = _OCR_CANCEL_EVENTS.get(job_id)
        if ev is not None:
            ev.set()
        if job.status == "QUEUED" and ev is None:
            job.status = "CANCELLED"
            job.completed_at = datetime.now(UTC)
            job.summary_message = "OCR job cancelled while queued."
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="OCR_JOB_CANCELLED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={"case_id": case_row.id, "job_id": job.id},
                ),
            )
        session.commit()
        dto = self._repo.get_job_dto(session, case_id=case_row.id, job_id=job.id)
        assert dto is not None
        return dto

    @staticmethod
    def recover_interrupted_jobs(session: Session) -> int:
        """Mark leftover QUEUED/RUNNING OCR jobs as FAILED after process restart."""
        orphans = (
            session.execute(
                select(OcrJobModel).where(OcrJobModel.status.in_(["QUEUED", "RUNNING"]))
            )
            .scalars()
            .all()
        )
        now = datetime.now(UTC)
        for row in orphans:
            row.status = "FAILED"
            row.completed_at = now
            row.summary_message = "OCR job was interrupted by application restart."
        session.flush()
        return len(orphans)
