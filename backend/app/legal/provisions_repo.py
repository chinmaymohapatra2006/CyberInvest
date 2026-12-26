"""Repository for canonical statutory provisions preserving exact section lookups."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.legal_models import LegalActModel, LegalProvisionModel


class LegalProvisionRepository:
    """Lookup & controlled upsert for LegalProvisionModel entries."""

    @staticmethod
    def get_by_id(session: Session, provision_id: str) -> LegalProvisionModel | None:
        return session.get(LegalProvisionModel, provision_id)

    @staticmethod
    def get_by_act_and_section(
        session: Session, act_id: str, section_number: str
    ) -> LegalProvisionModel | None:
        return session.execute(
            select(LegalProvisionModel).where(
                LegalProvisionModel.act_id == act_id,
                LegalProvisionModel.section_number == section_number.strip(),
            )
        ).scalar_one_or_none()

    @staticmethod
    def find_by_act_code_and_section(
        session: Session, act_code: str, section_number: str
    ) -> tuple[LegalActModel, LegalProvisionModel] | None:
        row = session.execute(
            select(LegalActModel, LegalProvisionModel)
            .join(LegalProvisionModel, LegalProvisionModel.act_id == LegalActModel.id)
            .where(
                LegalActModel.act_code == act_code.strip().upper(),
                LegalProvisionModel.section_number == section_number.strip(),
            )
        ).first()
        if row is None:
            return None
        return row[0], row[1]

    @staticmethod
    def get_or_create(
        session: Session,
        *,
        act_id: str,
        section_number: str,
        heading: str,
        topic_tags: list[str],
        keywords: str,
        repealed_or_superseded: bool,
    ) -> tuple[LegalProvisionModel, bool]:
        sec_clean = section_number.strip()
        existing = LegalProvisionRepository.get_by_act_and_section(session, act_id, sec_clean)
        if existing is not None:
            existing.heading = heading
            existing.topic_tags_json = json.dumps(topic_tags)
            existing.keywords = keywords
            existing.repealed_or_superseded = repealed_or_superseded
            session.flush()
            return existing, False

        created = LegalProvisionModel(
            id=str(uuid.uuid4()),
            act_id=act_id,
            section_number=sec_clean,
            heading=heading,
            topic_tags_json=json.dumps(topic_tags),
            keywords=keywords,
            repealed_or_superseded=repealed_or_superseded,
            created_at=datetime.now(UTC),
        )
        session.add(created)
        session.flush()
        return created, True
