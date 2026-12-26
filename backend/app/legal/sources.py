"""Authoritative Indian Government & Statutory Legal Source Registry."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.legal_models import LegalSourceAuthorityModel

OFFICIAL_DOMAIN_ALLOWLIST: frozenset[str] = frozenset(
    {
        "www.indiacode.nic.in",
        "indiacode.nic.in",
        "egazette.gov.in",
        "www.mha.gov.in",
        "mha.gov.in",
        "www.meity.gov.in",
        "meity.gov.in",
        "dot.gov.in",
        "www.trai.gov.in",
        "trai.gov.in",
        "fiuindia.gov.in",
    }
)

DEFAULT_AUTHORITIES: tuple[dict[str, str], ...] = (
    {
        "code": "INDIA_CODE",
        "name": "India Code (Legislative Department, Ministry of Law and Justice)",
        "official_base_url": "https://www.indiacode.nic.in",
    },
    {
        "code": "EGAZETTE",
        "name": "Official Gazette of India (Department of Publication)",
        "official_base_url": "https://egazette.gov.in",
    },
    {
        "code": "MHA",
        "name": "Ministry of Home Affairs, Government of India",
        "official_base_url": "https://www.mha.gov.in",
    },
    {
        "code": "MEITY",
        "name": "Ministry of Electronics and Information Technology (MeitY)",
        "official_base_url": "https://www.meity.gov.in",
    },
    {
        "code": "DOT",
        "name": "Department of Telecommunications (DoT)",
        "official_base_url": "https://dot.gov.in",
    },
    {
        "code": "TRAI",
        "name": "Telecom Regulatory Authority of India (TRAI)",
        "official_base_url": "https://www.trai.gov.in",
    },
    {
        "code": "FIU_IND",
        "name": "Financial Intelligence Unit - India (PMLA Authority)",
        "official_base_url": "https://fiuindia.gov.in",
    },
)


class LegalSourceRegistry:
    """Enforces official source allowlisting; rejects blogs & unofficial summaries."""

    @staticmethod
    def is_official_url(url: str) -> bool:
        try:
            parsed = urlparse(url.strip())
        except ValueError:
            return False
        if parsed.scheme != "https" or not parsed.netloc:
            return False
        host = parsed.netloc.lower().split(":")[0]
        return host in OFFICIAL_DOMAIN_ALLOWLIST

    @staticmethod
    def ensure_default_authorities(session: Session) -> dict[str, LegalSourceAuthorityModel]:
        existing = {
            row.code: row
            for row in session.execute(select(LegalSourceAuthorityModel)).scalars().all()
        }
        now = datetime.now(UTC)
        for item in DEFAULT_AUTHORITIES:
            if item["code"] not in existing:
                row = LegalSourceAuthorityModel(
                    id=str(uuid.uuid4()),
                    code=item["code"],
                    name=item["name"],
                    official_base_url=item["official_base_url"],
                    jurisdiction="INDIA",
                    is_official=True,
                    created_at=now,
                )
                session.add(row)
                existing[row.code] = row
        session.flush()
        return existing
