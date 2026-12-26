"""Parameterized offline search across Acts, sections, headings, keywords, & topics."""

from __future__ import annotations

import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.legal_models import (
    LegalActModel,
    LegalPackageModel,
    LegalProvisionModel,
    LegalSourceAuthorityModel,
)
from app.legal.contracts import ProvisionSearchResult
from app.legal.versions import VersionManager


class LegalSearchService:
    """Queries locally stored official legal references without external network calls."""

    @staticmethod
    def search(
        session: Session,
        *,
        query: str | None = None,
        act_code: str | None = None,
        section_number: str | None = None,
        topic: str | None = None,
        incident_date: date | None = None,
        limit: int = 25,
    ) -> list[ProvisionSearchResult]:
        stmt = (
            select(LegalProvisionModel, LegalActModel, LegalSourceAuthorityModel)
            .join(LegalActModel, LegalActModel.id == LegalProvisionModel.act_id)
            .join(
                LegalSourceAuthorityModel,
                LegalSourceAuthorityModel.id == LegalActModel.source_authority_id,
            )
        )
        if act_code and act_code.strip():
            stmt = stmt.where(LegalActModel.act_code == act_code.strip().upper())
        if section_number and section_number.strip():
            stmt = stmt.where(
                LegalProvisionModel.section_number.ilike(f"{section_number.strip()}%")
            )

        rows = session.execute(stmt.order_by(LegalActModel.short_name, LegalProvisionModel.section_number)).all()  # noqa: E501

        q_clean = query.strip().lower() if query and query.strip() else None
        topic_clean = topic.strip().lower() if topic and topic.strip() else None

        pkg_cache: dict[str, str] = {
            p.id: p.status for p in session.execute(select(LegalPackageModel)).scalars().all()
        }

        hits: list[ProvisionSearchResult] = []
        for prov, act, auth in rows:
            ver = VersionManager.resolve_for_date(session, prov.id, incident_date)
            if ver is None:
                continue

            tags: list[str] = json.loads(prov.topic_tags_json or "[]")
            if topic_clean and not any(topic_clean in t.lower() for t in tags):
                continue

            if q_clean:
                haystack = " ".join(
                    [
                        act.act_code.lower(),
                        act.act_name.lower(),
                        act.short_name.lower(),
                        prov.section_number.lower(),
                        prov.heading.lower(),
                        prov.keywords.lower(),
                        ver.summary_text.lower(),
                        (ver.statutory_text or "").lower(),
                        " ".join(t.lower() for t in tags),
                    ]
                )
                if q_clean not in haystack:
                    continue

            hits.append(
                ProvisionSearchResult(
                    provision_id=prov.id,
                    version_id=ver.id,
                    act_code=act.act_code,
                    act_name=act.act_name,
                    short_name=act.short_name,
                    section_number=prov.section_number,
                    heading=prov.heading,
                    topic_tags=tags,
                    statutory_text=ver.statutory_text,
                    is_verbatim_text=ver.is_verbatim_text,
                    summary_text=ver.summary_text,
                    version_identifier=ver.version_identifier,
                    effective_from=ver.effective_from,
                    effective_to=ver.effective_to,
                    repealed_or_superseded=prov.repealed_or_superseded,
                    amendment_note=ver.amendment_note,
                    verification_status=ver.verification_status,
                    verified_at=ver.verified_at,
                    official_source_name=auth.name,
                    official_source_url=ver.official_source_url,
                    package_status=pkg_cache.get(ver.package_id, "ACTIVE"),
                )
            )
            if len(hits) >= limit:
                break
        return hits
