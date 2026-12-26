"""Append-only legal amendment recording & history inspection."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.legal_models import LegalAmendmentModel


class AmendmentManager:
    """Preserves amendment transitions without altering historical statutory text."""

    @staticmethod
    def record_amendment(
        session: Session,
        *,
        provision_id: str,
        from_version_id: str | None,
        to_version_id: str,
        amending_act_or_gazette: str,
        effective_date: date | None,
        change_summary: str,
    ) -> LegalAmendmentModel:
        row = LegalAmendmentModel(
            id=str(uuid.uuid4()),
            provision_id=provision_id,
            from_version_id=from_version_id,
            to_version_id=to_version_id,
            amending_act_or_gazette=amending_act_or_gazette[:256],
            effective_date=effective_date,
            change_summary=change_summary,
            recorded_at=datetime.now(UTC),
        )
        session.add(row)
        session.flush()
        return row

    @staticmethod
    def list_for_provision(session: Session, provision_id: str) -> list[LegalAmendmentModel]:
        return list(
            session.execute(
                select(LegalAmendmentModel)
                .where(LegalAmendmentModel.provision_id == provision_id)
                .order_by(LegalAmendmentModel.recorded_at.asc())
            )
            .scalars()
            .all()
        )
