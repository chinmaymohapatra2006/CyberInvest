"""Orchestration service for Preview, Human Confirmation, Finalization, Regeneration & Export."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases.authorization import CaseAuthorizationService
from app.config import AppSettings, load_settings
from app.database.document_models import GeneratedDocumentEventModel, GeneratedDocumentModel
from app.documents.builders import build_email_draft_model, build_letter_model, build_report_model
from app.documents.contracts import DocumentRenderModel
from app.documents.escaping import sanitize_output_filename
from app.documents.provenance_resolver import ReportProvenanceResolver
from app.documents.renderers import render_docx_bytes, render_pdf_bytes, render_txt_bytes
from app.documents.storage import DocumentStorageService
from app.documents.templates import TemplateManager
from app.exceptions import ConflictAppError, NotFoundAppError, ValidationAppError
from app.security import ActorContext, AuthorizationService, Permission


class DocumentGenerationService:
    """Case-isolated, human-confirmed investigation document generation service."""

    def __init__(
        self,
        settings: AppSettings | None = None,
        *,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._settings = settings or load_settings()
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)
        self._storage = DocumentStorageService(self._settings)

    def _authorize_io_docs(self, session: Session, actor: ActorContext, case_id: str | None):
        self._authz.authorize(session, actor, Permission.REPORT_GENERATE)
        if case_id is not None:
            return self._case_authz.authorize_case_access(session, actor, case_id)
        return None

    def list_templates(self, session: Session, actor: ActorContext) -> list[dict[str, Any]]:
        self._authorize_io_docs(session, actor, None)
        rows = TemplateManager.ensure_builtin_templates(session)
        session.commit()
        return [
            {
                "id": r.id,
                "template_code": r.template_code,
                "document_type": r.document_type,
                "language": r.language,
                "version": r.version,
                "name": r.name,
                "description": r.description,
                "required_fields": json.loads(r.required_fields_json or "[]"),
                "allowed_formats": json.loads(r.template_schema_json or "{}").get(
                    "allowed_formats", []
                ),
            }
            for r in rows
            if r.is_active
        ]

    def create_preview(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        *,
        document_type: str,
        output_format: str,
        template_code: str,
        fields: dict[str, str],
        selected_analysis_job_ids: list[str] | None = None,
        selected_legal_reference_ids: list[str] | None = None,
        selected_evidence_file_ids: list[str] | None = None,
        sensitive_identifiers_confirmed: bool = False,
        include_confidential_case_details: bool = False,
        parent_document_id: str | None = None,
    ) -> GeneratedDocumentModel:
        case_row = self._authorize_io_docs(session, actor, case_id)
        assert case_row is not None

        tpl, tpl_schema = TemplateManager.resolve_template(
            session,
            template_code=template_code,
            document_type=document_type,
            output_format=output_format,
        )
        resolved = ReportProvenanceResolver.resolve(
            session,
            case_row,
            selected_analysis_job_ids=selected_analysis_job_ids,
            selected_legal_reference_ids=selected_legal_reference_ids,
            selected_evidence_file_ids=selected_evidence_file_ids,
        )

        self._audit.record(
            session,
            AuditEventInput(
                event_type="DOC_GENERATION_REQUESTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "document_type": document_type,
                    "template_code": tpl.template_code,
                    "template_version": tpl.version,
                },
            ),
        )

        try:
            if document_type == "REPORT":
                render_model = build_report_model(
                    session=session,
                    case_row=case_row,
                    actor=actor,
                    template=tpl,
                    template_schema=tpl_schema,
                    resolved=resolved,
                    fields=fields,
                )
            elif document_type == "OFFICIAL_LETTER":
                render_model = build_letter_model(
                    session=session,
                    case_row=case_row,
                    actor=actor,
                    template=tpl,
                    template_schema=tpl_schema,
                    resolved=resolved,
                    fields=fields,
                    sensitive_identifiers_confirmed=sensitive_identifiers_confirmed,
                    selected_legal_reference_ids=selected_legal_reference_ids or [],
                )
            elif document_type == "EMAIL_DRAFT":
                render_model = build_email_draft_model(
                    case_row=case_row,
                    actor=actor,
                    template=tpl,
                    template_schema=tpl_schema,
                    resolved=resolved,
                    fields=fields,
                    sensitive_identifiers_confirmed=sensitive_identifiers_confirmed,
                    include_confidential_case_details=include_confidential_case_details,
                )
            else:
                raise ValidationAppError(f"Unsupported document_type '{document_type}'.")
        except Exception as exc:
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="DOC_GENERATION_FAILED",
                    result="FAILURE",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "document_type": document_type,
                        "template_code": tpl.template_code,
                        "reason": type(exc).__name__,
                    },
                ),
            )
            session.commit()
            raise

        next_version = 1
        if parent_document_id:
            max_ver = (
                session.execute(
                    select(func.max(GeneratedDocumentModel.version_number)).where(
                        GeneratedDocumentModel.case_id == case_row.id,
                        GeneratedDocumentModel.document_type == document_type,
                        GeneratedDocumentModel.template_code == tpl.template_code,
                    )
                ).scalar_one()
                or 1
            )
            next_version = int(max_ver) + 1

        now = datetime.now(UTC)
        doc_id = str(uuid.uuid4())
        out_name = sanitize_output_filename(
            case_row.crime_number, document_type, next_version, output_format
        )
        selected_meta = {
            "analysis_job_ids": selected_analysis_job_ids or [],
            "legal_reference_ids": selected_legal_reference_ids or [],
            "evidence_file_ids": selected_evidence_file_ids or [],
            "fields": fields,
            "include_confidential_case_details": include_confidential_case_details,
        }

        doc_row = GeneratedDocumentModel(
            id=doc_id,
            case_id=case_row.id,
            document_type=document_type,
            format=output_format,
            language=tpl.language,
            version_number=next_version,
            parent_document_id=parent_document_id,
            is_superseded=False,
            status="PREVIEW",
            template_id=tpl.id,
            template_code=tpl.template_code,
            template_version=tpl.version,
            title=render_model.title[:256],
            output_filename=out_name,
            source_fingerprint_sha256=resolved.source_fingerprint_sha256,
            selected_sources_json=json.dumps(selected_meta, sort_keys=True),
            rendered_preview_json=json.dumps(render_model.to_dict()),
            sensitive_identifiers_confirmed=sensitive_identifiers_confirmed,
            created_by_id=actor.user_id,
            created_at=now,
        )
        session.add(doc_row)
        session.flush()
        session.add(
            GeneratedDocumentEventModel(
                id=str(uuid.uuid4()),
                case_id=case_row.id,
                document_id=doc_id,
                actor_id=actor.user_id,
                event_type="PREVIEW_CREATED",
                detail=f"Preview v{next_version} created using {tpl.template_code} v{tpl.version}.",  # noqa: E501
                occurred_at=now,
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="DOC_PREVIEW_CREATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "document_id": doc_id,
                    "document_type": document_type,
                    "template_code": tpl.template_code,
                    "template_version": tpl.version,
                },
            ),
        )
        session.commit()
        return doc_row

    def finalize_document(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        document_id: str,
        *,
        confirm_finalization: bool,
    ) -> GeneratedDocumentModel:
        if not confirm_finalization:
            raise ValidationAppError(
                "Explicit IO confirmation (confirm_finalization=true) is required to finalize."
            )
        case_row = self._authorize_io_docs(session, actor, case_id)
        assert case_row is not None

        doc_row = session.execute(
            select(GeneratedDocumentModel).where(
                GeneratedDocumentModel.id == document_id,
                GeneratedDocumentModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if doc_row is None:
            raise NotFoundAppError(
                error_code="DOCUMENT_NOT_FOUND",
                message="Authorized generated document was not found.",
            )
        if doc_row.status == "FINALIZED":
            return doc_row
        if doc_row.status != "PREVIEW":
            raise ConflictAppError(
                error_code="DOCUMENT_NOT_FINALIZABLE",
                message=f"Document in status '{doc_row.status}' cannot be finalized.",
            )

        selected_meta = json.loads(doc_row.selected_sources_json or "{}")
        live_resolved = ReportProvenanceResolver.resolve(
            session,
            case_row,
            selected_analysis_job_ids=selected_meta.get("analysis_job_ids"),
            selected_legal_reference_ids=selected_meta.get("legal_reference_ids"),
            selected_evidence_file_ids=selected_meta.get("evidence_file_ids"),
        )
        if live_resolved.source_fingerprint_sha256 != doc_row.source_fingerprint_sha256:
            doc_row.status = "INVALIDATED"
            doc_row.error_detail = (
                "Underlying case, evidence, analysis, or legal references changed after preview."
            )
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="DOC_PREVIEW_INVALIDATED",
                    result="DENIED",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={"case_id": case_row.id, "document_id": doc_row.id},
                ),
            )
            session.commit()
            raise ConflictAppError(
                error_code="PREVIEW_INVALIDATED",
                message=(
                    "Source data changed after preview generation; generate a new preview before "
                    "finalizing."
                ),
            )

        try:
            render_model = DocumentRenderModel.from_dict(
                json.loads(doc_row.rendered_preview_json or "{}")
            )
            if doc_row.format == "PDF":
                content_bytes = render_pdf_bytes(render_model)
            elif doc_row.format == "DOCX":
                content_bytes = render_docx_bytes(render_model)
            elif doc_row.format == "TXT":
                content_bytes = render_txt_bytes(render_model)
            else:
                raise ValidationAppError(f"Unsupported format '{doc_row.format}'.")

            relpath, sha256_hex, size_bytes = self._storage.write_finalized_document(
                session,
                case_id=case_row.id,
                document_id=doc_row.id,
                version_number=doc_row.version_number,
                ext=doc_row.format,
                content_bytes=content_bytes,
            )
        except Exception as exc:
            doc_row.status = "FAILED"
            doc_row.error_detail = f"Document finalization failed ({type(exc).__name__})."
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="DOC_GENERATION_FAILED",
                    result="FAILURE",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "document_id": doc_row.id,
                        "reason": type(exc).__name__,
                    },
                ),
            )
            session.commit()
            raise

        # Supersede prior finalized parent version if regenerating
        if doc_row.parent_document_id:
            parent = session.execute(
                select(GeneratedDocumentModel).where(
                    GeneratedDocumentModel.id == doc_row.parent_document_id,
                    GeneratedDocumentModel.case_id == case_row.id,
                )
            ).scalar_one_or_none()
            if parent is not None and parent.status == "FINALIZED":
                parent.is_superseded = True

        now = datetime.now(UTC)
        doc_row.status = "FINALIZED"
        doc_row.storage_relpath = relpath
        doc_row.file_sha256 = sha256_hex
        doc_row.file_size_bytes = size_bytes
        doc_row.finalized_by_id = actor.user_id
        doc_row.finalized_at = now
        session.add(
            GeneratedDocumentEventModel(
                id=str(uuid.uuid4()),
                case_id=case_row.id,
                document_id=doc_row.id,
                actor_id=actor.user_id,
                event_type="FINALIZED",
                detail=f"Finalized {doc_row.format} sha256={sha256_hex}",
                occurred_at=now,
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="DOC_FINALIZED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "document_id": doc_row.id,
                    "document_type": doc_row.document_type,
                    "version_number": doc_row.version_number,
                    "file_sha256": sha256_hex,
                },
            ),
        )
        session.commit()
        return doc_row

    def regenerate_document(
        self, session: Session, actor: ActorContext, case_id: str, document_id: str
    ) -> GeneratedDocumentModel:
        case_row = self._authorize_io_docs(session, actor, case_id)
        assert case_row is not None
        prev = session.execute(
            select(GeneratedDocumentModel).where(
                GeneratedDocumentModel.id == document_id,
                GeneratedDocumentModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if prev is None:
            raise NotFoundAppError(
                error_code="DOCUMENT_NOT_FOUND",
                message="Authorized generated document was not found.",
            )
        meta = json.loads(prev.selected_sources_json or "{}")
        return self.create_preview(
            session,
            actor,
            case_id,
            document_type=prev.document_type,
            output_format=prev.format,
            template_code=prev.template_code,
            fields=dict(meta.get("fields", {})),
            selected_analysis_job_ids=meta.get("analysis_job_ids"),
            selected_legal_reference_ids=meta.get("legal_reference_ids"),
            selected_evidence_file_ids=meta.get("evidence_file_ids"),
            sensitive_identifiers_confirmed=prev.sensitive_identifiers_confirmed,
            include_confidential_case_details=bool(
                meta.get("include_confidential_case_details", False)
            ),
            parent_document_id=prev.id,
        )

    def list_documents(
        self, session: Session, actor: ActorContext, case_id: str
    ) -> list[GeneratedDocumentModel]:
        case_row = self._authorize_io_docs(session, actor, case_id)
        assert case_row is not None
        return list(
            session.execute(
                select(GeneratedDocumentModel)
                .where(GeneratedDocumentModel.case_id == case_row.id)
                .order_by(GeneratedDocumentModel.created_at.desc())
            )
            .scalars()
            .all()
        )

    def get_document_detail(
        self, session: Session, actor: ActorContext, case_id: str, document_id: str
    ) -> tuple[GeneratedDocumentModel, list[GeneratedDocumentEventModel]]:
        case_row = self._authorize_io_docs(session, actor, case_id)
        assert case_row is not None
        doc_row = session.execute(
            select(GeneratedDocumentModel).where(
                GeneratedDocumentModel.id == document_id,
                GeneratedDocumentModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if doc_row is None:
            raise NotFoundAppError(
                error_code="DOCUMENT_NOT_FOUND",
                message="Authorized generated document was not found.",
            )
        events = list(
            session.execute(
                select(GeneratedDocumentEventModel)
                .where(
                    GeneratedDocumentEventModel.document_id == doc_row.id,
                    GeneratedDocumentEventModel.case_id == case_row.id,
                )
                .order_by(GeneratedDocumentEventModel.occurred_at.asc())
            )
            .scalars()
            .all()
        )
        return doc_row, events

    def download_document(
        self, session: Session, actor: ActorContext, case_id: str, document_id: str
    ) -> tuple[GeneratedDocumentModel, bytes]:
        doc_row, _ = self.get_document_detail(session, actor, case_id, document_id)
        if doc_row.status != "FINALIZED" or not doc_row.storage_relpath:
            raise ConflictAppError(
                error_code="DOCUMENT_NOT_FINALIZED",
                message="Only finalized documents can be downloaded.",
            )
        raw_bytes = self._storage.read_finalized_bytes(doc_row.storage_relpath)
        now = datetime.now(UTC)
        session.add(
            GeneratedDocumentEventModel(
                id=str(uuid.uuid4()),
                case_id=doc_row.case_id,
                document_id=doc_row.id,
                actor_id=actor.user_id,
                event_type="EXPORTED",
                detail=f"Downloaded by {actor.username}",
                occurred_at=now,
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="DOC_EXPORTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": doc_row.case_id,
                    "document_id": doc_row.id,
                    "file_sha256": doc_row.file_sha256,
                },
            ),
        )
        session.commit()
        return doc_row, raw_bytes
