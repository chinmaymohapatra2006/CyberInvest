"""SQLAlchemy ORM models for Versioned Indian Legal References, Packages & Case Advisory."""

from __future__ import annotations

from datetime import UTC, date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


def utcnow() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)


class LegalSourceAuthorityModel(Base):
    """Official statutory or regulatory issuing authority (India Code, eGazette, DoT, etc.)."""

    __tablename__ = "legal_source_authorities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    official_base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(64), nullable=False, default="INDIA")
    is_official: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class LegalPackageModel(Base):
    """Integrity-verified offline legal reference package installed in CyberInvest AI."""

    __tablename__ = "legal_packages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'SUPERSEDED', 'OUTDATED')",
            name="ck_legal_pkg_status_valid",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    package_version: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at_package: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    installed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    installed_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_status: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ACTIVE")
    provisions_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")


class LegalActModel(Base):
    """Statutory Act or regulatory instrument (BNS, BNSS, BSA, IT Act, PMLA, Telecom Act)."""

    __tablename__ = "legal_acts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('IN_FORCE', 'REPEALED', 'PARTIALLY_COMMENCED')",
            name="ck_legal_act_status_valid",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    act_code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    act_name: Mapped[str] = mapped_column(String(256), nullable=False)
    short_name: Mapped[str] = mapped_column(String(64), nullable=False)
    act_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    enactment_year: Mapped[int] = mapped_column(Integer, nullable=False)
    commencement_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    repealed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    repeals_act_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="IN_FORCE")
    source_authority_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_source_authorities.id", ondelete="RESTRICT"), nullable=False
    )
    official_url: Mapped[str] = mapped_column(String(512), nullable=False)


class LegalProvisionModel(Base):
    """Canonical statutory section header under a LegalActModel."""

    __tablename__ = "legal_provisions"
    __table_args__ = (
        UniqueConstraint("act_id", "section_number", name="uq_legal_prov_act_sec"),
        Index("ix_legal_prov_act_sec", "act_id", "section_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    act_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_acts.id", ondelete="RESTRICT"), nullable=False
    )
    section_number: Mapped[str] = mapped_column(String(64), nullable=False)
    heading: Mapped[str] = mapped_column(String(256), nullable=False)
    topic_tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="")
    current_version_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    repealed_or_superseded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class LegalProvisionVersionModel(Base):
    """Versioned statutory text/summary & dates preserving historical text permanently."""

    __tablename__ = "legal_provision_versions"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('VERIFIED_OFFICIAL_TEXT', "
            "'VERIFIED_OFFICIAL_SUMMARY', 'UNVERIFIED', 'OUTDATED')",
            name="ck_legal_ver_status_valid",
        ),
        UniqueConstraint("provision_id", "version_identifier", name="uq_legal_prov_ver_id"),
        Index("ix_legal_pver_prov_current", "provision_id", "is_current"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    provision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_provisions.id", ondelete="RESTRICT"), nullable=False
    )
    version_identifier: Mapped[str] = mapped_column(String(64), nullable=False)
    package_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_packages.id", ondelete="RESTRICT"), nullable=False
    )
    statutory_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_verbatim_text: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    summary_text: Mapped[str] = mapped_column(Text, nullable=False)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    amendment_note: Mapped[str | None] = mapped_column(String(512), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    official_source_url: Mapped[str] = mapped_column(String(512), nullable=False)
    source_authority_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_source_authorities.id", ondelete="RESTRICT"), nullable=False
    )
    provision_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LegalAmendmentModel(Base):
    """Append-only amendment & transition timeline between provision versions."""

    __tablename__ = "legal_amendments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    provision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_provisions.id", ondelete="RESTRICT"), nullable=False
    )
    from_version_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"), nullable=True
    )
    to_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"), nullable=False
    )
    amending_act_or_gazette: Mapped[str] = mapped_column(String(256), nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    change_summary: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class LegalVerificationRecordModel(Base):
    """Source verification ledger linking provision versions to official authorities."""

    __tablename__ = "legal_verifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    provision_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"), nullable=False
    )
    verified_by: Mapped[str] = mapped_column(String(128), nullable=False)
    authority_url: Mapped[str] = mapped_column(String(512), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class LegalSearchLogModel(Base):
    """Records IO legal searches without storing sensitive investigation case narratives."""

    __tablename__ = "legal_search_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    query_text: Mapped[str] = mapped_column(String(256), nullable=False)
    act_filter: Mapped[str | None] = mapped_column(String(64), nullable=True)
    results_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    searched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class CaseLegalReferenceModel(Base):
    """Case-scoped advisory request & human-verification legal reference record."""

    __tablename__ = "case_legal_references"
    __table_args__ = (Index("ix_case_legal_case_created", "case_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    provision_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_provisions.id", ondelete="RESTRICT"), nullable=False
    )
    provision_version_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("legal_provision_versions.id", ondelete="RESTRICT"), nullable=False
    )
    requested_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    question_asked: Mapped[str] = mapped_column(String(512), nullable=False)
    advisory_payload_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    requires_legal_cell_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    marked_for_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    review_notes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
