"""System-managed output document storage strictly isolated from evidence folders."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AppSettings
from app.database.evidence_models import EvidenceFolderAssignmentModel
from app.exceptions import ConflictAppError, NotFoundAppError, ValidationAppError


def _paths_overlap(a: Path, b: Path) -> bool:
    ra, rb = a.resolve(), b.resolve()
    return ra == rb or ra in rb.parents or rb in ra.parents


class DocumentStorageService:
    """Manages safe, non-overwriting atomic file storage outside evidence folders."""

    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings

    def get_output_root(self) -> Path:
        if self._settings.documents_output_dir:
            root = Path(self._settings.documents_output_dir).resolve()
        else:
            root = (Path.cwd() / "__cyberinvest_generated_docs__").resolve()
        root.mkdir(parents=True, exist_ok=True)
        return root

    def assert_not_inside_evidence_folders(self, session: Session, case_id: str) -> Path:
        root = self.get_output_root()
        assigned = (
            session.execute(
                select(EvidenceFolderAssignmentModel).where(
                    EvidenceFolderAssignmentModel.case_id == case_id
                )
            )
            .scalars()
            .all()
        )
        for folder in assigned:
            try:
                ev_path = Path(folder.folder_path_resolved).resolve()
            except OSError:
                continue
            if _paths_overlap(root, ev_path):
                raise ConflictAppError(
                    error_code="UNSAFE_DOCUMENT_OUTPUT_DIR",
                    message=(
                        "Configured documents output directory overlaps an assigned evidence "
                        "folder; writing inside evidence folders is prohibited."
                    ),
                )
        return root

    def write_finalized_document(
        self,
        session: Session,
        *,
        case_id: str,
        document_id: str,
        version_number: int,
        ext: str,
        content_bytes: bytes,
    ) -> tuple[str, str, int]:
        """Write finalized document bytes atomically without overwriting prior files.

        Returns (relative_storage_path_posix, sha256_hex, size_bytes).
        """
        root = self.assert_not_inside_evidence_folders(session, case_id)
        clean_ext = ext.lower().lstrip(".")
        if clean_ext not in {"pdf", "docx", "txt"}:
            raise ValidationAppError("Unsupported document extension.")

        case_dir = (root / case_id).resolve()
        if root not in case_dir.parents:
            raise ValidationAppError("Invalid case directory path.")
        case_dir.mkdir(parents=True, exist_ok=True)

        target_name = f"{document_id}_v{version_number}.{clean_ext}"
        target_path = (case_dir / target_name).resolve()
        if target_path.exists():
            raise ConflictAppError(
                error_code="DOCUMENT_VERSION_IMMUTABLE",
                message="Existing finalized document version cannot be overwritten.",
            )

        digest = hashlib.sha256(content_bytes).hexdigest()

        fd, tmp_name = tempfile.mkstemp(
            prefix=".doc_tmp_",
            suffix=f".{clean_ext}",
            dir=str(case_dir),
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content_bytes)
                handle.flush()
                os.fsync(handle.fileno())
            tmp_path.replace(target_path)
        except Exception:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise

        # Re-read digest check verifying disk integrity immediately.
        disk_hash = hashlib.sha256(target_path.read_bytes()).hexdigest()
        if disk_hash != digest:
            target_path.unlink(missing_ok=True)
            raise RuntimeError("Generated document disk hash verification failed.")

        relpath = f"{case_id}/{target_name}"
        return relpath, digest, len(content_bytes)

    def read_finalized_bytes(self, storage_relpath: str) -> bytes:
        if not storage_relpath or ".." in Path(storage_relpath).parts or "\\" in storage_relpath:
            raise ValidationAppError("Invalid stored document relative path.")
        root = self.get_output_root()
        target = (root / storage_relpath).resolve()
        if root not in target.parents or not target.is_file():
            raise NotFoundAppError(
                error_code="GENERATED_DOCUMENT_FILE_MISSING",
                message="Finalized document file was not found in managed storage.",
            )
        return target.read_bytes()
