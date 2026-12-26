"""FastAPI routes for Offline Legal Reference Search, Packages & Case Advisory."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_permission
from app.database import get_db_session
from app.legal import LegalPackageVerifier, LegalReferenceService
from app.schemas.legal import (
    CaseLegalAdvisoryRequest,
    CaseLegalReferenceDTO,
    InstallLegalPackageRequest,
    InstallLegalPackageResponse,
    LegalAmendmentDTO,
    LegalApplicabilityDTO,
    LegalPackageStatusDTO,
    LegalProvisionDetailResponse,
    LegalSearchResultDTO,
    LegalVersionDTO,
    MarkLegalReviewRequest,
)
from app.security import ActorContext, Permission

router = APIRouter(tags=["legal-reference"])


def _get_legal_service(request: Request) -> LegalReferenceService:
    svc = getattr(request.app.state, "legal_service", None)
    if svc is None:
        svc = LegalReferenceService()
        request.app.state.legal_service = svc
    return svc


@router.get("/legal/search", response_model=list[LegalSearchResultDTO])
def search_legal_provisions(
    query: str | None = Query(default=None, max_length=128),
    act_code: str | None = Query(default=None, max_length=64),
    section_number: str | None = Query(default=None, max_length=64),
    topic: str | None = Query(default=None, max_length=64),
    incident_date: date | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=50),
    actor: ActorContext = Depends(require_permission(Permission.LEGAL_REFERENCE_VIEW)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> list[LegalSearchResultDTO]:
    """Search verified local Indian legal references without external calls."""
    hits = svc.search_provisions(
        session,
        actor,
        query=query,
        act_code=act_code,
        section_number=section_number,
        topic=topic,
        incident_date=incident_date,
        limit=limit,
    )
    return [LegalSearchResultDTO(**h.__dict__) for h in hits]


@router.get("/legal/provisions/{provision_id}", response_model=LegalProvisionDetailResponse)
def get_legal_provision_detail(
    provision_id: str,
    incident_date: date | None = Query(default=None),
    actor: ActorContext = Depends(require_permission(Permission.LEGAL_REFERENCE_VIEW)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> LegalProvisionDetailResponse:
    """Return detailed provision versions, amendments, date applicability, & source URL."""
    import json

    d = svc.get_provision_detail(session, actor, provision_id, incident_date=incident_date)
    prov = d["provision"]
    act = d["act"]
    auth = d["authority"]
    sel = d["selected_version"]
    app = d["applicability"]

    def _v_dto(v) -> LegalVersionDTO:
        return LegalVersionDTO(
            id=v.id,
            version_identifier=v.version_identifier,
            statutory_text=v.statutory_text,
            is_verbatim_text=v.is_verbatim_text,
            summary_text=v.summary_text,
            effective_from=v.effective_from,
            effective_to=v.effective_to,
            amendment_note=v.amendment_note,
            verification_status=v.verification_status,
            verified_at=v.verified_at,
            official_source_url=v.official_source_url,
            is_current=v.is_current,
        )

    return LegalProvisionDetailResponse(
        provision_id=prov.id,
        act_code=act.act_code,
        act_name=act.act_name,
        short_name=act.short_name,
        section_number=prov.section_number,
        heading=prov.heading,
        topic_tags=json.loads(prov.topic_tags_json or "[]"),
        repealed_or_superseded=prov.repealed_or_superseded,
        official_authority_name=auth.name if auth else "Official Authority",
        selected_version=_v_dto(sel),
        all_versions=[_v_dto(v) for v in d["all_versions"]],
        amendments=[
            LegalAmendmentDTO(
                id=a.id,
                amending_act_or_gazette=a.amending_act_or_gazette,
                effective_date=a.effective_date,
                change_summary=a.change_summary,
                recorded_at=a.recorded_at,
            )
            for a in d["amendments"]
        ],
        applicability=LegalApplicabilityDTO(**app.__dict__),
        disclaimer=d["disclaimer"],
    )


@router.get("/legal/packages/status", response_model=list[LegalPackageStatusDTO])
def list_legal_package_status(
    actor: ActorContext = Depends(require_permission(Permission.AUTH_SELF)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> list[LegalPackageStatusDTO]:
    """List installed offline legal reference package versions & staleness state."""
    return [LegalPackageStatusDTO(**p) for p in svc.get_package_status(session, actor)]


@router.post("/legal/packages/install", response_model=InstallLegalPackageResponse, status_code=201)
def install_legal_update_package(
    payload: InstallLegalPackageRequest,
    actor: ActorContext = Depends(require_permission(Permission.LEGAL_PACKAGE_MANAGE)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> InstallLegalPackageResponse:
    """Admin-only integrity-verified offline legal reference package installation."""
    pkg, stats = svc.install_package(session, actor, payload.package_payload)
    outdated = LegalPackageVerifier.is_outdated(pkg.source_verified_at)
    return InstallLegalPackageResponse(
        installed_package=LegalPackageStatusDTO(
            id=pkg.id,
            package_version=pkg.package_version,
            title=pkg.title,
            created_at_package=pkg.created_at_package,
            source_verified_at=pkg.source_verified_at,
            installed_at=pkg.installed_at,
            manifest_sha256=pkg.manifest_sha256,
            signature_status=pkg.signature_status,
            status=pkg.status,
            is_outdated=outdated,
            provisions_count=pkg.provisions_count,
        ),
        provisions_added=stats["provisions_added"],
        new_versions=stats["new_versions"],
        unchanged_duplicates=stats["unchanged_duplicates"],
    )


@router.post(
    "/cases/{case_id}/legal/advisory",
    response_model=list[CaseLegalReferenceDTO],
    status_code=201,
)
def request_case_legal_advisory(
    case_id: str,
    payload: CaseLegalAdvisoryRequest,
    actor: ActorContext = Depends(require_permission(Permission.LEGAL_REFERENCE_VIEW)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> list[CaseLegalReferenceDTO]:
    """Generate case-scoped structured legal references requiring human verification."""
    items = svc.generate_case_advisory(
        session,
        actor,
        case_id,
        question_asked=payload.question_asked,
        selected_facts=payload.selected_facts,
        legal_topic=payload.legal_topic,
        act_code=payload.act_code,
        section_number=payload.section_number,
    )
    return [CaseLegalReferenceDTO(**item) for item in items]


@router.get("/cases/{case_id}/legal/references", response_model=list[CaseLegalReferenceDTO])
def list_case_legal_references(
    case_id: str,
    actor: ActorContext = Depends(require_permission(Permission.LEGAL_REFERENCE_VIEW)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> list[CaseLegalReferenceDTO]:
    """List case-linked legal reference advisory history for an authorized IO."""
    return [CaseLegalReferenceDTO(**item) for item in svc.list_case_references(session, actor, case_id)]  # noqa: E501


@router.patch(
    "/cases/{case_id}/legal/references/{reference_id}/mark-review",
    response_model=CaseLegalReferenceDTO,
)
def mark_case_legal_reference_review(
    case_id: str,
    reference_id: str,
    payload: MarkLegalReviewRequest,
    actor: ActorContext = Depends(require_permission(Permission.LEGAL_REFERENCE_VIEW)),
    session: Session = Depends(get_db_session),
    svc: LegalReferenceService = Depends(_get_legal_service),
) -> CaseLegalReferenceDTO:
    """Flag a case-linked legal reference for mandatory Legal Cell verification."""
    return CaseLegalReferenceDTO(
        **svc.mark_reference_for_review(
            session, actor, case_id, reference_id, notes=payload.notes
        )
    )
