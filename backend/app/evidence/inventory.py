"""Controlled, iterative, bounded evidence folder inventory service.

Purpose:
    Recursively walks an assigned local evidence folder using an explicit stack
    (avoiding call-stack recursion limits), detects file categories safely without
    parsing contents, computes streaming SHA-256 baselines, detects changes and
    missing files across scans, and isolates per-file errors.
"""

from __future__ import annotations

import os
import stat
import time
import uuid
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.config import AppSettings
from app.database.evidence_models import (
    EvidenceFileModel,
    EvidenceFolderAssignmentModel,
    EvidenceHashObservationModel,
    EvidenceScanTaskModel,
)
from app.evidence.change_detection import assess_file_change
from app.evidence.classification import suggest_classification
from app.evidence.file_type_detector import detect_file_type
from app.evidence.filesystem_guard import (
    FILE_ATTRIBUTE_REPARSE_POINT,
    PathSecurityError,
    _has_reparse_point,
    validate_evidence_root_folder,
)
from app.evidence.hashing import (
    HashCancelledError,
    HashSizeLimitError,
    compute_sha256_streaming,
)
from app.evidence.safe_file_access import SafeFileAccessService
from app.schemas.evidence import (
    EvidenceCategory,
    IntegrityStatus,
    InventoryStatus,
    ScanTaskStatus,
    SignatureStatus,
)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class FileInventoryService:
    """Executes bounded, read-only folder inventory and SHA-256 baseline/rescan checks."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        file_access: SafeFileAccessService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._settings = settings
        self._file_access = file_access or SafeFileAccessService()
        self._audit = audit_service or AuditService()

    def execute_scan(
        self,
        session: Session,
        *,
        scan_task: EvidenceScanTaskModel,
        folder_assignment: EvidenceFolderAssignmentModel,
        actor_id: str,
        actor_role: str,
        cancel_check: Callable[[], bool],
    ) -> EvidenceScanTaskModel:
        """Execute a bounded folder scan, updating progress and preserving history."""
        started_wall = time.monotonic()
        now = datetime.now(UTC)
        scan_task.status = ScanTaskStatus.RUNNING.value
        scan_task.started_at = now
        session.commit()

        warnings: list[str] = []
        discovered_files: list[str] = []
        seen_relpaths: set[str] = set()

        try:
            approved_root = validate_evidence_root_folder(folder_assignment.folder_path_resolved)
        except PathSecurityError as exc:
            return self._fail_scan(
                session,
                scan_task=scan_task,
                actor_id=actor_id,
                actor_role=actor_role,
                message=str(exc),
            )

        # Phase A: Iterative stack walk to discover regular files within depth/count bounds.
        stack: deque[tuple[Path, int]] = deque([(approved_root, 0)])
        aborted_early = False

        while stack:
            if cancel_check():
                aborted_early = True
                break
            max_dur = self._settings.evidence_max_scan_duration_seconds
            if (time.monotonic() - started_wall) > max_dur:
                warnings.append("Scan reached maximum configured duration limit.")
                aborted_early = True
                break

            current_dir, depth = stack.pop()
            if depth > self._settings.evidence_max_recursion_depth:
                scan_task.warning_count += 1
                warnings.append("Skipped directory exceeding maximum recursion depth.")
                continue

            try:
                with os.scandir(current_dir) as it:
                    entries = sorted(it, key=lambda e: e.name.lower())
            except PermissionError:
                scan_task.warning_count += 1
                warnings.append(f"Permission denied reading directory '{current_dir.name}'.")
                continue
            except OSError:
                scan_task.error_count += 1
                warnings.append(f"Error listing directory '{current_dir.name}'.")
                continue

            for entry in entries:
                if cancel_check():
                    aborted_early = True
                    break
                entry_path = Path(entry.path)
                if _has_reparse_point(entry_path):
                    scan_task.warning_count += 1
                    warnings.append(
                        f"Skipped symlink/junction '{entry.name}' outside safety boundary."
                    )
                    continue
                try:
                    st = os.lstat(entry_path)
                except OSError:
                    scan_task.warning_count += 1
                    warnings.append(f"Could not stat entry '{entry.name}'.")
                    continue

                if getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
                    scan_task.warning_count += 1
                    continue

                if stat.S_ISDIR(st.st_mode):
                    # Exclude system-managed generated document directories from evidence scans.
                    if entry.name.lower() == "__cyberinvest_generated_docs__":
                        continue
                    docs_dir_cfg = self._settings.documents_output_dir
                    if docs_dir_cfg:
                        try:
                            if entry_path.resolve() == Path(docs_dir_cfg).resolve():
                                continue
                        except OSError:
                            pass
                    if depth + 1 > self._settings.evidence_max_recursion_depth:
                        scan_task.warning_count += 1
                        warnings.append(
                            f"Directory '{entry.name}' exceeds maximum recursion depth."
                        )
                    else:
                        stack.append((entry_path, depth + 1))
                elif stat.S_ISREG(st.st_mode):
                    if len(discovered_files) >= self._settings.evidence_max_files_per_scan:
                        scan_task.warning_count += 1
                        warnings.append("Reached maximum file count per scan limit.")
                        aborted_early = True
                        break
                    rel_posix = entry_path.relative_to(approved_root).as_posix()
                    discovered_files.append(rel_posix)
                else:
                    scan_task.warning_count += 1
                    warnings.append(f"Skipped special non-regular file '{entry.name}'.")

            if aborted_early:
                break

        scan_task.total_discovered = len(discovered_files)
        session.commit()

        if cancel_check():
            return self._cancel_scan(
                session,
                scan_task=scan_task,
                actor_id=actor_id,
                actor_role=actor_role,
                message="Scan cancelled by officer during directory discovery.",
            )

        # Load existing file map for this (case, folder_assignment) to detect changes & missing.
        existing_rows = (
            session.execute(
                select(EvidenceFileModel).where(
                    EvidenceFileModel.case_id == scan_task.case_id,
                    EvidenceFileModel.folder_assignment_id == folder_assignment.id,
                )
            )
            .scalars()
            .all()
        )
        existing_by_rel = {r.relative_path: r for r in existing_rows}

        # Phase B: Process each discovered file safely in read-only streaming mode.
        for rel_path in discovered_files:
            if cancel_check():
                return self._cancel_scan(
                    session,
                    scan_task=scan_task,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    message="Scan cancelled by officer.",
                )
            max_dur = self._settings.evidence_max_scan_duration_seconds
            if (time.monotonic() - started_wall) > max_dur:
                scan_task.warning_count += 1
                warnings.append("Scan stopped at maximum configured duration limit.")
                aborted_early = True
                break
            if scan_task.total_bytes_hashed >= self._settings.evidence_max_total_scan_bytes:
                scan_task.warning_count += 1
                warnings.append("Reached maximum total scan size limit.")
                aborted_early = True
                break

            seen_relpaths.add(rel_path)
            filename = Path(rel_path).name[:255]
            existing = existing_by_rel.get(rel_path)
            obs_time = datetime.now(UTC)

            try:
                with self._file_access.open_readonly(approved_root, rel_path) as (
                    stream,
                    size_bytes,
                    mtime_epoch,
                ):
                    if size_bytes > self._settings.evidence_max_file_size_bytes:
                        raise HashSizeLimitError(
                            "File exceeds maximum individual size eligible for hashing."
                        )
                    if (
                        scan_task.total_bytes_hashed + size_bytes
                        > self._settings.evidence_max_total_scan_bytes
                    ):
                        raise HashSizeLimitError(
                            "Hashing this file would exceed maximum total scan byte limit."
                        )

                    type_res = detect_file_type(stream, filename=filename, file_size=size_bytes)
                    stream.seek(0)
                    hash_res = compute_sha256_streaming(
                        stream,
                        chunk_size=self._settings.evidence_hash_chunk_size_bytes,
                        max_bytes=self._settings.evidence_max_file_size_bytes,
                        cancel_check=cancel_check,
                    )

                observed_mtime = (
                    datetime.fromtimestamp(mtime_epoch, tz=UTC)
                    if mtime_epoch is not None
                    else None
                )
                scan_task.total_bytes_hashed += size_bytes

                if existing is None:
                    ev_id = str(uuid.uuid4())
                    sug_class, class_src = suggest_classification(
                        relative_path=rel_path,
                        detected_category=type_res.detected_category,
                    )
                    inv_status = (
                        InventoryStatus.WARNING
                        if type_res.warning_detail
                        else InventoryStatus.INVENTORIED
                    )
                    if inv_status == InventoryStatus.WARNING:
                        scan_task.warning_count += 1

                    ev_row = EvidenceFileModel(
                        id=ev_id,
                        case_id=scan_task.case_id,
                        folder_assignment_id=folder_assignment.id,
                        relative_path=rel_path,
                        filename=filename,
                        file_extension=type_res.extension,
                        detected_category=type_res.detected_category.value,
                        signature_status=type_res.signature_status.value,
                        pdf_text_capability=type_res.pdf_text_capability,
                        size_bytes=size_bytes,
                        file_modified_at=observed_mtime,
                        initial_scan_at=obs_time,
                        last_seen_scan_id=scan_task.id,
                        baseline_sha256=hash_res.digest_hex,
                        latest_sha256=hash_res.digest_hex,
                        integrity_status=IntegrityStatus.MATCH.value,
                        inventory_status=inv_status.value,
                        warning_detail=type_res.warning_detail,
                        classification=sug_class.value,
                        classification_source=class_src.value,
                        requires_change_acknowledgement=False,
                    )
                    session.add(ev_row)
                    session.flush()
                    session.add(
                        EvidenceHashObservationModel(
                            id=str(uuid.uuid4()),
                            evidence_file_id=ev_id,
                            case_id=scan_task.case_id,
                            scan_task_id=scan_task.id,
                            algorithm=hash_res.algorithm,
                            hash_value=hash_res.digest_hex,
                            file_size_bytes=size_bytes,
                            duration_ms=hash_res.duration_ms,
                            observed_at=obs_time,
                            observed_by_id=actor_id,
                            observation_kind="INITIAL_BASELINE",
                            verification_result=IntegrityStatus.MATCH.value,
                            detail="Initial baseline SHA-256 recorded.",
                        )
                    )
                    self._audit.record(
                        session,
                        AuditEventInput(
                            event_type="INITIAL_HASH_CREATED",
                            result="SUCCESS",
                            actor_id=actor_id,
                            actor_role=actor_role,
                            metadata={
                                "case_id": scan_task.case_id,
                                "evidence_file_id": ev_id,
                                "scan_task_id": scan_task.id,
                            },
                        ),
                    )
                else:
                    assessment = assess_file_change(
                        baseline_sha256=existing.baseline_sha256,
                        baseline_size_bytes=existing.size_bytes,
                        baseline_modified_at=existing.file_modified_at,
                        baseline_category=EvidenceCategory(existing.detected_category),
                        observed_sha256=hash_res.digest_hex,
                        observed_size_bytes=size_bytes,
                        observed_modified_at=observed_mtime,
                        observed_category=type_res.detected_category,
                    )
                    existing.last_seen_scan_id = scan_task.id
                    existing.latest_sha256 = hash_res.digest_hex
                    existing.integrity_status = assessment.integrity_status.value
                    existing.signature_status = type_res.signature_status.value
                    existing.pdf_text_capability = type_res.pdf_text_capability

                    if existing.baseline_sha256 is None:
                        existing.baseline_sha256 = hash_res.digest_hex
                        existing.size_bytes = size_bytes
                        existing.file_modified_at = observed_mtime

                    if assessment.integrity_status == IntegrityStatus.CHANGED:
                        existing.inventory_status = InventoryStatus.WARNING.value
                        existing.requires_change_acknowledgement = True
                        existing.warning_detail = assessment.detail
                        scan_task.warning_count += 1
                        self._audit.record(
                            session,
                            AuditEventInput(
                                event_type="HASH_MISMATCH",
                                result="FAILURE",
                                actor_id=actor_id,
                                actor_role=actor_role,
                                metadata={
                                    "case_id": scan_task.case_id,
                                    "evidence_file_id": existing.id,
                                    "scan_task_id": scan_task.id,
                                },
                            ),
                        )
                    else:
                        existing.requires_change_acknowledgement = False
                        if assessment.has_warning:
                            existing.inventory_status = InventoryStatus.WARNING.value
                            existing.warning_detail = assessment.detail
                            scan_task.warning_count += 1
                        elif type_res.warning_detail:
                            existing.inventory_status = InventoryStatus.WARNING.value
                            existing.warning_detail = type_res.warning_detail
                            scan_task.warning_count += 1
                        else:
                            existing.inventory_status = InventoryStatus.INVENTORIED.value
                            existing.warning_detail = None

                    session.add(
                        EvidenceHashObservationModel(
                            id=str(uuid.uuid4()),
                            evidence_file_id=existing.id,
                            case_id=scan_task.case_id,
                            scan_task_id=scan_task.id,
                            algorithm=hash_res.algorithm,
                            hash_value=hash_res.digest_hex,
                            file_size_bytes=size_bytes,
                            duration_ms=hash_res.duration_ms,
                            observed_at=obs_time,
                            observed_by_id=actor_id,
                            observation_kind="RESCAN",
                            verification_result=assessment.integrity_status.value,
                            detail=assessment.detail,
                        )
                    )

            except HashCancelledError:
                return self._cancel_scan(
                    session,
                    scan_task=scan_task,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    message="Scan cancelled by officer during file hashing.",
                )
            except (PermissionError, PathSecurityError, HashSizeLimitError, OSError) as exc:
                scan_task.error_count += 1
                self._record_unreadable_file(
                    session,
                    scan_task=scan_task,
                    folder_id=folder_assignment.id,
                    existing=existing,
                    rel_path=rel_path,
                    filename=filename,
                    obs_time=obs_time,
                    actor_id=actor_id,
                    actor_role=actor_role,
                    detail=str(exc),
                )

            scan_task.processed_count += 1
            if scan_task.processed_count % 25 == 0:
                session.commit()

        # Phase C: Detect previously inventoried files now missing from folder (only on full walk).
        if not aborted_early:
            for rel_path, old_row in existing_by_rel.items():
                if rel_path not in seen_relpaths:
                    old_row.integrity_status = IntegrityStatus.MISSING.value
                    old_row.inventory_status = InventoryStatus.MISSING.value
                    old_row.requires_change_acknowledgement = True
                    old_row.warning_detail = "File was not found during latest inventory scan."
                    scan_task.warning_count += 1
                    session.add(
                        EvidenceHashObservationModel(
                            id=str(uuid.uuid4()),
                            evidence_file_id=old_row.id,
                            case_id=scan_task.case_id,
                            scan_task_id=scan_task.id,
                            algorithm="SHA-256",
                            hash_value=None,
                            file_size_bytes=None,
                            duration_ms=0,
                            observed_at=datetime.now(UTC),
                            observed_by_id=actor_id,
                            observation_kind="RESCAN",
                            verification_result=IntegrityStatus.MISSING.value,
                            detail="File missing during folder rescan.",
                        )
                    )
                    self._audit.record(
                        session,
                        AuditEventInput(
                            event_type="FILE_MISSING_DETECTED",
                            result="FAILURE",
                            actor_id=actor_id,
                            actor_role=actor_role,
                            metadata={
                                "case_id": scan_task.case_id,
                                "evidence_file_id": old_row.id,
                                "scan_task_id": scan_task.id,
                            },
                        ),
                    )

        done_at = datetime.now(UTC)
        has_issues = scan_task.warning_count > 0 or scan_task.error_count > 0 or aborted_early
        scan_task.status = (
            ScanTaskStatus.COMPLETED_WITH_WARNINGS.value
            if has_issues
            else ScanTaskStatus.COMPLETED.value
        )
        scan_task.completed_at = done_at
        if warnings:
            scan_task.summary_message = "; ".join(dict.fromkeys(warnings))[:512]
        elif scan_task.error_count > 0:
            scan_task.summary_message = (
                f"Completed with {scan_task.error_count} file error(s) and "
                f"{scan_task.warning_count} warning(s)."
            )
        else:
            scan_task.summary_message = (
                f"Scanned {scan_task.processed_count} file(s) with zero warnings."
            )

        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_SCAN_COMPLETED",
                result="SUCCESS",
                actor_id=actor_id,
                actor_role=actor_role,
                metadata={
                    "case_id": scan_task.case_id,
                    "scan_task_id": scan_task.id,
                    "status": scan_task.status,
                    "processed_count": scan_task.processed_count,
                    "warning_count": scan_task.warning_count,
                    "error_count": scan_task.error_count,
                },
            ),
        )
        session.commit()
        return scan_task

    def _record_unreadable_file(
        self,
        session: Session,
        *,
        scan_task: EvidenceScanTaskModel,
        folder_id: str,
        existing: EvidenceFileModel | None,
        rel_path: str,
        filename: str,
        obs_time: datetime,
        actor_id: str,
        actor_role: str,
        detail: str,
    ) -> None:
        safe_detail = detail[:512]
        if existing is None:
            ev_id = str(uuid.uuid4())
            ext = Path(filename).suffix.lower()[:32]
            ev_row = EvidenceFileModel(
                id=ev_id,
                case_id=scan_task.case_id,
                folder_assignment_id=folder_id,
                relative_path=rel_path,
                filename=filename,
                file_extension=ext,
                detected_category=EvidenceCategory.UNSUPPORTED.value,
                signature_status=SignatureStatus.UNKNOWN.value,
                pdf_text_capability=None,
                size_bytes=0,
                file_modified_at=None,
                initial_scan_at=obs_time,
                last_seen_scan_id=scan_task.id,
                baseline_sha256=None,
                latest_sha256=None,
                integrity_status=IntegrityStatus.UNREADABLE.value,
                inventory_status=InventoryStatus.ERROR.value,
                warning_detail=safe_detail,
                classification="OTHER",
                classification_source="SYSTEM_SUGGESTION",
                requires_change_acknowledgement=True,
            )
            session.add(ev_row)
            session.flush()
            target_id = ev_id
            obs_kind = "INITIAL_BASELINE"
        else:
            existing.last_seen_scan_id = scan_task.id
            existing.integrity_status = IntegrityStatus.UNREADABLE.value
            existing.inventory_status = InventoryStatus.ERROR.value
            existing.warning_detail = safe_detail
            existing.requires_change_acknowledgement = True
            target_id = existing.id
            obs_kind = "RESCAN"

        session.add(
            EvidenceHashObservationModel(
                id=str(uuid.uuid4()),
                evidence_file_id=target_id,
                case_id=scan_task.case_id,
                scan_task_id=scan_task.id,
                algorithm="SHA-256",
                hash_value=None,
                file_size_bytes=None,
                duration_ms=0,
                observed_at=obs_time,
                observed_by_id=actor_id,
                observation_kind=obs_kind,
                verification_result=IntegrityStatus.UNREADABLE.value,
                detail=safe_detail,
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_FILE_ERROR",
                result="FAILURE",
                actor_id=actor_id,
                actor_role=actor_role,
                metadata={
                    "case_id": scan_task.case_id,
                    "evidence_file_id": target_id,
                    "scan_task_id": scan_task.id,
                },
            ),
        )

    def _cancel_scan(
        self,
        session: Session,
        *,
        scan_task: EvidenceScanTaskModel,
        actor_id: str,
        actor_role: str,
        message: str,
    ) -> EvidenceScanTaskModel:
        scan_task.status = ScanTaskStatus.CANCELLED.value
        scan_task.completed_at = datetime.now(UTC)
        scan_task.summary_message = message[:512]
        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_SCAN_CANCELLED",
                result="SUCCESS",
                actor_id=actor_id,
                actor_role=actor_role,
                metadata={
                    "case_id": scan_task.case_id,
                    "scan_task_id": scan_task.id,
                    "processed_count": scan_task.processed_count,
                },
            ),
        )
        session.commit()
        return scan_task

    def _fail_scan(
        self,
        session: Session,
        *,
        scan_task: EvidenceScanTaskModel,
        actor_id: str,
        actor_role: str,
        message: str,
    ) -> EvidenceScanTaskModel:
        scan_task.status = ScanTaskStatus.FAILED.value
        scan_task.completed_at = datetime.now(UTC)
        scan_task.summary_message = message[:512]
        self._audit.record(
            session,
            AuditEventInput(
                event_type="EVIDENCE_SCAN_FAILED",
                result="FAILURE",
                actor_id=actor_id,
                actor_role=actor_role,
                metadata={
                    "case_id": scan_task.case_id,
                    "scan_task_id": scan_task.id,
                },
            ),
        )
        session.commit()
        return scan_task
