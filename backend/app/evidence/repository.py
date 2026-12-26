"""Case-scoped evidence repository for inventory queries and hash observations."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from app.database.evidence_models import (
    EvidenceFileModel,
    EvidenceHashObservationModel,
    EvidenceSelectionModel,
)
from app.schemas.evidence import (
    ClassificationSource,
    EvidenceCategory,
    EvidenceClassification,
    EvidenceFileDetailDTO,
    EvidenceFileDTO,
    EvidenceListResponse,
    HashObservationDTO,
    IntegrityStatus,
    InventoryStatus,
    SignatureStatus,
)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class EvidenceFilterParams:
    """Validated filter parameters strictly applied inside a single authorized case."""

    search: str | None = None
    category: EvidenceCategory | None = None
    classification: EvidenceClassification | None = None
    integrity_status: IntegrityStatus | None = None
    selected_only: bool | None = None
    page: int = 1
    page_size: int = 20


class EvidenceRepository:
    """Data-access layer strictly scoping all queries by case_id."""

    def list_files(
        self,
        session: Session,
        *,
        case_id: str,
        filters: EvidenceFilterParams,
    ) -> EvidenceListResponse:
        base = (
            select(EvidenceFileModel, EvidenceSelectionModel.is_selected)
            .outerjoin(
                EvidenceSelectionModel,
                (EvidenceSelectionModel.evidence_file_id == EvidenceFileModel.id)
                & (EvidenceSelectionModel.case_id == EvidenceFileModel.case_id),
            )
            .where(EvidenceFileModel.case_id == case_id)
        )

        if filters.category is not None:
            base = base.where(EvidenceFileModel.detected_category == filters.category.value)
        if filters.classification is not None:
            base = base.where(EvidenceFileModel.classification == filters.classification.value)
        if filters.integrity_status is not None:
            base = base.where(
                EvidenceFileModel.integrity_status == filters.integrity_status.value
            )
        if filters.selected_only is True:
            base = base.where(EvidenceSelectionModel.is_selected.is_(True))
        if filters.search:
            term = filters.search.strip()[:100].lower()
            if term:
                pattern = f"%{_escape_like(term)}%"
                base = base.where(
                    or_(
                        func.lower(EvidenceFileModel.filename).like(pattern, escape="\\"),
                        func.lower(EvidenceFileModel.relative_path).like(pattern, escape="\\"),
                    )
                )

        total = int(session.execute(select(func.count()).select_from(base.subquery())).scalar_one())
        selected_count = int(
            session.execute(
                select(func.count(EvidenceSelectionModel.id)).where(
                    EvidenceSelectionModel.case_id == case_id,
                    EvidenceSelectionModel.is_selected.is_(True),
                )
            ).scalar_one()
        )
        changed_count = int(
            session.execute(
                select(func.count(EvidenceFileModel.id)).where(
                    EvidenceFileModel.case_id == case_id,
                    EvidenceFileModel.integrity_status.in_(
                        ["CHANGED", "MISSING", "UNREADABLE", "VERIFICATION_ERROR"]
                    ),
                )
            ).scalar_one()
        )

        page = max(filters.page, 1)
        page_size = min(max(filters.page_size, 1), 100)
        offset = (page - 1) * page_size
        total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1

        rows = session.execute(
            base.order_by(asc(EvidenceFileModel.relative_path))
            .limit(page_size)
            .offset(offset)
        ).all()

        return EvidenceListResponse(
            items=[self.to_file_dto(f, bool(sel)) for f, sel in rows],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            selected_count=selected_count,
            changed_count=changed_count,
        )

    def get_file_detail(
        self, session: Session, *, case_id: str, file_id: str
    ) -> EvidenceFileDetailDTO | None:
        row = session.execute(
            select(EvidenceFileModel, EvidenceSelectionModel.is_selected)
            .outerjoin(
                EvidenceSelectionModel,
                (EvidenceSelectionModel.evidence_file_id == EvidenceFileModel.id)
                & (EvidenceSelectionModel.case_id == EvidenceFileModel.case_id),
            )
            .where(
                EvidenceFileModel.id == file_id,
                EvidenceFileModel.case_id == case_id,
            )
        ).first()
        if row is None:
            return None
        ev_file, is_sel = row
        obs_rows = (
            session.execute(
                select(EvidenceHashObservationModel)
                .where(
                    EvidenceHashObservationModel.evidence_file_id == ev_file.id,
                    EvidenceHashObservationModel.case_id == case_id,
                )
                .order_by(desc(EvidenceHashObservationModel.observed_at))
                .limit(100)
            )
            .scalars()
            .all()
        )
        return EvidenceFileDetailDTO(
            file=self.to_file_dto(ev_file, bool(is_sel)),
            observations=[self.to_obs_dto(o) for o in obs_rows],
        )

    @staticmethod
    def to_file_dto(row: EvidenceFileModel, is_selected: bool) -> EvidenceFileDTO:
        return EvidenceFileDTO(
            id=row.id,
            case_id=row.case_id,
            folder_assignment_id=row.folder_assignment_id,
            relative_path=row.relative_path,
            filename=row.filename,
            file_extension=row.file_extension,
            detected_category=EvidenceCategory(row.detected_category),
            signature_status=SignatureStatus(row.signature_status),
            pdf_text_capability=row.pdf_text_capability,
            size_bytes=row.size_bytes,
            file_modified_at=_as_utc_opt(row.file_modified_at),
            initial_scan_at=_as_utc(row.initial_scan_at),
            baseline_sha256=row.baseline_sha256,
            latest_sha256=row.latest_sha256,
            integrity_status=IntegrityStatus(row.integrity_status),
            inventory_status=InventoryStatus(row.inventory_status),
            warning_detail=row.warning_detail,
            classification=EvidenceClassification(row.classification),
            classification_source=ClassificationSource(row.classification_source),
            requires_change_acknowledgement=row.requires_change_acknowledgement,
            is_selected=is_selected,
        )

    @staticmethod
    def to_obs_dto(row: EvidenceHashObservationModel) -> HashObservationDTO:
        return HashObservationDTO(
            id=row.id,
            evidence_file_id=row.evidence_file_id,
            case_id=row.case_id,
            scan_task_id=row.scan_task_id,
            algorithm=row.algorithm,
            hash_value=row.hash_value,
            file_size_bytes=row.file_size_bytes,
            duration_ms=row.duration_ms,
            observed_at=_as_utc(row.observed_at),
            observed_by_id=row.observed_by_id,
            observation_kind=row.observation_kind,  # type: ignore[arg-type]
            verification_result=IntegrityStatus(row.verification_result),
            detail=row.detail,
        )
