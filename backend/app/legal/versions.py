"""Version-aware statutory provision management preserving historical versions."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.legal_models import LegalProvisionModel, LegalProvisionVersionModel


class VersionManager:
    """Stores immutable historical versions and resolves date-scoped provision versions."""

    @staticmethod
    def list_versions(session: Session, provision_id: str) -> list[LegalProvisionVersionModel]:
        return list(
            session.execute(
                select(LegalProvisionVersionModel)
                .where(LegalProvisionVersionModel.provision_id == provision_id)
                .order_by(LegalProvisionVersionModel.effective_from.asc())
            )
            .scalars()
            .all()
        )

    @staticmethod
    def get_current_version(
        session: Session, provision_id: str
    ) -> LegalProvisionVersionModel | None:
        return session.execute(
            select(LegalProvisionVersionModel)
            .where(
                LegalProvisionVersionModel.provision_id == provision_id,
                LegalProvisionVersionModel.is_current.is_(True),
            )
            .limit(1)
        ).scalar_one_or_none()

    @staticmethod
    def resolve_for_date(
        session: Session,
        provision_id: str,
        incident_date: date | None,
    ) -> LegalProvisionVersionModel | None:
        """Select historical version matching incident_date, else current version."""
        versions = VersionManager.list_versions(session, provision_id)
        if not versions:
            return None
        if incident_date is None:
            for v in versions:
                if v.is_current:
                    return v
            return versions[-1]

        matching = [
            v
            for v in versions
            if (v.effective_from is None or v.effective_from <= incident_date)
            and (v.effective_to is None or incident_date <= v.effective_to)
        ]
        if matching:
            return matching[-1]
        for v in versions:
            if v.is_current:
                return v
        return versions[-1]

    @staticmethod
    def create_version_if_changed(
        session: Session,
        *,
        provision: LegalProvisionModel,
        version_identifier: str,
        package_id: str,
        statutory_text: str | None,
        is_verbatim_text: bool,
        summary_text: str,
        effective_from: date | None,
        effective_to: date | None,
        amendment_note: str | None,
        verification_status: str,
        verified_at: datetime,
        official_source_url: str,
        source_authority_id: str,
        provision_sha256: str,
        is_current: bool = True,
    ) -> tuple[LegalProvisionVersionModel, bool, str | None]:
        """Insert a new immutable version without overwriting prior versions.

        Returns (version_row, created_new_bool, previous_version_id_or_None).
        """
        existing_same_id = session.execute(
            select(LegalProvisionVersionModel).where(
                LegalProvisionVersionModel.provision_id == provision.id,
                LegalProvisionVersionModel.version_identifier == version_identifier,
            )
        ).scalar_one_or_none()
        if existing_same_id is not None:
            return existing_same_id, False, None

        prev_current = VersionManager.get_current_version(session, provision.id)
        if (
            prev_current is not None
            and prev_current.provision_sha256 == provision_sha256
            and is_current
        ):
            # Identical canonical hash; duplicate provision unchanged.
            return prev_current, False, None

        prev_id = prev_current.id if prev_current else None
        if prev_current is not None and is_current:
            prev_current.is_current = False

        new_ver = LegalProvisionVersionModel(
            id=str(uuid.uuid4()),
            provision_id=provision.id,
            version_identifier=version_identifier,
            package_id=package_id,
            statutory_text=statutory_text,
            is_verbatim_text=is_verbatim_text,
            summary_text=summary_text,
            effective_from=effective_from,
            effective_to=effective_to,
            amendment_note=amendment_note,
            verification_status=verification_status,
            verified_at=verified_at or datetime.now(UTC),
            official_source_url=official_source_url,
            source_authority_id=source_authority_id,
            provision_sha256=provision_sha256,
            is_current=is_current,
        )
        session.add(new_ver)
        session.flush()
        if is_current:
            provision.current_version_id = new_ver.id
        return new_ver, True, prev_id
