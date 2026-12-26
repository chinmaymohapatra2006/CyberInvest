"""FastAPI routes for Case-Scoped Report, Official Letter, and Email Draft Generation."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_settings, require_permission
from app.config import AppSettings
from app.database import get_db_session
from app.documents import DocumentGenerationService
from app.schemas.documents import (
    CreateDocumentPreviewRequest,
    DocumentEventDTO,
    DocumentTemplateDTO,
    FinalizeDocumentRequest,
    GeneratedDocumentDetailResponse,
    GeneratedDocumentDTO,
)
from app.security import ActorContext, Permission

router = APIRouter(tags=["document-generation"])


def _get_doc_service(
    request: Request,
    settings: AppSettings = Depends(get_settings),
) -> DocumentGenerationService:
    svc = getattr(request.app.state, "document_generation_service", None)
    if svc is None:
        svc = DocumentGenerationService(settings=settings)
        request.app.state.document_generation_service = svc
    return svc


def _to_doc_dto(row) -> GeneratedDocumentDTO:
    return GeneratedDocumentDTO(
        id=row.id,
        case_id=row.case_id,
        document_type=row.document_type,
        format=row.format,
        language=row.language,
        version_number=row.version_number,
        parent_document_id=row.parent_document_id,
        is_superseded=row.is_superseded,
        status=row.status,
        template_code=row.template_code,
        template_version=row.template_version,
        title=row.title,
        output_filename=row.output_filename,
        file_sha256=row.file_sha256,
        file_size_bytes=row.file_size_bytes,
        source_fingerprint_sha256=row.source_fingerprint_sha256,
        rendered_preview=json.loads(row.rendered_preview_json or "{}"),
        sensitive_identifiers_confirmed=row.sensitive_identifiers_confirmed,
        created_by_id=row.created_by_id,
        finalized_by_id=row.finalized_by_id,
        created_at=row.created_at,
        finalized_at=row.finalized_at,
        error_detail=row.error_detail,
    )


@router.get("/documents/templates", response_model=list[DocumentTemplateDTO])
def list_document_templates(
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> list[DocumentTemplateDTO]:
    """List controlled, versioned English & Tamil document templates (IO only)."""
    return [DocumentTemplateDTO(**t) for t in svc.list_templates(session, actor)]


@router.post(
    "/cases/{case_id}/documents/preview",
    response_model=GeneratedDocumentDTO,
    status_code=201,
)
def create_document_preview(
    case_id: str,
    payload: CreateDocumentPreviewRequest,
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> GeneratedDocumentDTO:
    """Validate inputs & create a deterministic preview requiring human finalization."""
    row = svc.create_preview(
        session,
        actor,
        case_id,
        document_type=payload.document_type,
        output_format=payload.output_format,
        template_code=payload.template_code,
        fields=payload.fields,
        selected_analysis_job_ids=payload.selected_analysis_job_ids,
        selected_legal_reference_ids=payload.selected_legal_reference_ids,
        selected_evidence_file_ids=payload.selected_evidence_file_ids,
        sensitive_identifiers_confirmed=payload.sensitive_identifiers_confirmed,
        include_confidential_case_details=payload.include_confidential_case_details,
    )
    return _to_doc_dto(row)


@router.post(
    "/cases/{case_id}/documents/{document_id}/finalize",
    response_model=GeneratedDocumentDTO,
)
def finalize_document(
    case_id: str,
    document_id: str,
    payload: FinalizeDocumentRequest,
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> GeneratedDocumentDTO:
    """Render PDF/DOCX/TXT, compute SHA-256, and lock finalized document version."""
    row = svc.finalize_document(
        session,
        actor,
        case_id,
        document_id,
        confirm_finalization=payload.confirm_finalization,
    )
    return _to_doc_dto(row)


@router.post(
    "/cases/{case_id}/documents/{document_id}/regenerate",
    response_model=GeneratedDocumentDTO,
    status_code=201,
)
def regenerate_document_version(
    case_id: str,
    document_id: str,
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> GeneratedDocumentDTO:
    """Create a new version preview preserving previous document artifacts unchanged."""
    row = svc.regenerate_document(session, actor, case_id, document_id)
    return _to_doc_dto(row)


@router.get("/cases/{case_id}/documents", response_model=list[GeneratedDocumentDTO])
def list_case_documents(
    case_id: str,
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> list[GeneratedDocumentDTO]:
    """List previews, finalized versions, and superseded versions for an authorized case."""
    return [_to_doc_dto(r) for r in svc.list_documents(session, actor, case_id)]


@router.get(
    "/cases/{case_id}/documents/{document_id}",
    response_model=GeneratedDocumentDetailResponse,
)
def get_case_document_detail(
    case_id: str,
    document_id: str,
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> GeneratedDocumentDetailResponse:
    """Retrieve document metadata, preview payload, and immutable history."""
    row, events = svc.get_document_detail(session, actor, case_id, document_id)
    return GeneratedDocumentDetailResponse(
        document=_to_doc_dto(row),
        events=[
            DocumentEventDTO(
                id=e.id,
                actor_id=e.actor_id,
                event_type=e.event_type,
                detail=e.detail,
                occurred_at=e.occurred_at,
            )
            for e in events
        ],
    )


@router.get("/cases/{case_id}/documents/{document_id}/download")
def download_case_document(
    case_id: str,
    document_id: str,
    actor: ActorContext = Depends(require_permission(Permission.REPORT_GENERATE)),
    session: Session = Depends(get_db_session),
    svc: DocumentGenerationService = Depends(_get_doc_service),
) -> Response:
    """Download finalized PDF, DOCX, or TXT artifact cleanly and record export audit."""
    doc_row, raw_bytes = svc.download_document(session, actor, case_id, document_id)
    media_map = {
        "PDF": "application/pdf",
        "DOCX": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "TXT": "text/plain; charset=utf-8",
    }
    media_type = media_map.get(doc_row.format, "application/octet-stream")
    return Response(
        content=raw_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc_row.output_filename}"',
            "X-Document-SHA256": doc_row.file_sha256 or "",
        },
    )
