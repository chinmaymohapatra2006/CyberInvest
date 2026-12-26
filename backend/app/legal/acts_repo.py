"""Repository for statutory acts & regulatory instruments."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.legal_models import LegalActModel


class LegalActRepository:
    """Manages persistence and lookup for statutory LegalActModel records."""

    @staticmethod
    def list_acts(session: Session) -> list[LegalActModel]:
        return list(
            session.execute(select(LegalActModel).order_by(LegalActModel.short_name.asc()))
            .scalars()
            .all()
        )

    @staticmethod
    def get_by_code(session: Session, act_code: str) -> LegalActModel | None:
        return session.execute(
            select(LegalActModel).where(LegalActModel.act_code == act_code.strip().upper())
        ).scalar_one_or_none()

    @staticmethod
    def upsert_act(
        session: Session,
        *,
        act_code: str,
        act_name: str,
        short_name: str,
        act_number: str | None,
        enactment_year: int,
        commencement_date: date | None,
        repealed_date: date | None,
        repeals_act_code: str | None,
        status: str,
        source_authority_id: str,
        official_url: str,
    ) -> LegalActModel:
        code_norm = act_code.strip().upper()
        row = LegalActRepository.get_by_code(session, code_norm)
        if row is None:
            row = LegalActModel(
                id=str(uuid.uuid4()),
                act_code=code_norm,
                act_name=act_name,
                short_name=short_name,
                act_number=act_number,
                enactment_year=enactment_year,
                commencement_date=commencement_date,
                repealed_date=repealed_date,
                repeals_act_code=repeals_act_code,
                status=status,
                source_authority_id=source_authority_id,
                official_url=official_url,
            )
            session.add(row)
        else:
            row.act_name = act_name
            row.short_name = short_name
            row.status = status
            row.commencement_date = commencement_date
            row.repealed_date = repealed_date
            row.official_url = official_url
        session.flush()
        return row
