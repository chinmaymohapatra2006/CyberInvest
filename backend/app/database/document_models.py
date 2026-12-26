"""SQLAlchemy ORM models for Versioned Templates & Generated Investigation Documents."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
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


class DocumentTemplateModel(Base):
    """Controlled, versioned templates for reports, official letters, and email drafts."""

    __tablename__ = "document_templates"
    __table_args__ = (
        CheckConstraint(
            "document_type IN ('REPORT', 'OFFICIAL_LETTER', 'EMAIL_DRAFT')",
            name="ck_doc_tpl_type_valid",
        ),
        CheckConstraint("language IN ('en', 'ta')", name="ck_doc_tpl_lang_valid"),
        UniqueConstraint("template_code", "version", name="uq_doc_tpl_code_ver"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    template_code: Mapped[str] = mapped_column(String(64), nullable=False)
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    required_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    template_schema_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class DocumentTemplateRevisionModel(Base):
    """Append-only creation/modification history for controlled document templates."""

    __tablename__ = "document_template_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    template_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("document_templates.id", ondelete="RESTRICT"), nullable=False
    )
    template_code: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    change_note: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


class GeneratedDocumentModel(Base):
    """Case-scoped preview & finalized documents with immutable SHA-256 and version chains."""

    __tablename__ = "generated_documents"
    __table_args__ = (
        CheckConstraint(
            "document_type IN ('REPORT', 'OFFICIAL_LETTER', 'EMAIL_DRAFT')",
            name="ck_gen_doc_type_valid",
        ),
        CheckConstraint("format IN ('PDF', 'DOCX', 'TXT')", name="ck_gen_doc_fmt_valid"),
        CheckConstraint("language IN ('en', 'ta')", name="ck_gen_doc_lang_valid"),
        CheckConstraint(
            "status IN ('PREVIEW', 'FINALIZED', 'FAILED', 'INVALIDATED')",
            name="ck_gen_doc_status_valid",
        ),
        UniqueConstraint("id", "case_id", name="uq_gen_doc_id_case"),
        Index("ix_gen_doc_case_created", "case_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("cases.id", ondelete="RESTRICT"), nullable=False
    )
    document_type: Mapped[str] = mapped_column(String(24), nullable=False)
    format: Mapped[str] = mapped_column(String(16), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_document_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("generated_documents.id", ondelete="RESTRICT"), nullable=True
    )
    is_superseded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PREVIEW")

    template_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("document_templates.id", ondelete="RESTRICT"), nullable=False
    )
    template_code: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[str] = mapped_column(String(32), nullable=False)

    title: Mapped[str] = mapped_column(String(256), nullable=False)
    output_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_relpath: Mapped[str | None] = mapped_column(String(512), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    source_fingerprint_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    selected_sources_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    rendered_preview_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    sensitive_identifiers_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    created_by_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    finalized_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(String(512), nullable=True)


class GeneratedDocumentEventModel(Base):
    """Append-only document lifecycle ledger per case & generated document."""

    __tablename__ = "generated_document_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "case_id"],
            ["generated_documents.id", "generated_documents.case_id"],
            ondelete="CASCADE",
            name="fk_gen_doc_evt_same_case",
        ),
        Index("ix_gen_doc_evt_doc", "case_id", "document_id", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), nullable=False)
    document_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
