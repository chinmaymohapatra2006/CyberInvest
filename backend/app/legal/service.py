"""Coordinated Legal Reference & Advisory Service with RBAC, Case Isolation & Audit."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.cases.authorization import CaseAuthorizationService
from app.database.legal_models import (
    CaseLegalReferenceModel,
    LegalActModel,
    LegalPackageModel,
    LegalProvisionModel,
    LegalSearchLogModel,
    LegalSourceAuthorityModel,
)
from app.exceptions import NotFoundAppError
from app.legal.amendments import AmendmentManager
from app.legal.applicability import ApplicabilityAnalyzer
from app.legal.case_advisory import CaseLegalReferenceService
from app.legal.contracts import LEGAL_DISCLAIMER, ProvisionSearchResult
from app.legal.package_security import LegalPackageVerifier
from app.legal.search import LegalSearchService
from app.legal.update_manager import LegalUpdateManager
from app.legal.versions import VersionManager
from app.security import ActorContext, AuthorizationService, Permission


class LegalReferenceService:
    """Backend service boundary for offline Indian legal references and case advisory."""

    def __init__(
        self,
        *,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)

    def search_provisions(
        self,
        session: Session,
        actor: ActorContext,
        *,
        query: str | None = None,
        act_code: str | None = None,
        section_number: str | None = None,
        topic: str | None = None,
        incident_date: date | None = None,
        limit: int = 25,
    ) -> list[ProvisionSearchResult]:
        self._authz.authorize(session, actor, Permission.LEGAL_REFERENCE_VIEW)
        LegalUpdateManager.ensure_baseline_loaded(session)
        results = LegalSearchService.search(
            session,
            query=query,
            act_code=act_code,
            section_number=section_number,
            topic=topic,
            incident_date=incident_date,
            limit=limit,
        )
        session.add(
            LegalSearchLogModel(
                id=str(uuid.uuid4()),
                user_id=actor.user_id,
                query_text=(query or section_number or topic or act_code or "*")[:256],
                act_filter=act_code.strip().upper()[:64] if act_code else None,
                results_count=len(results),
                searched_at=datetime.now(UTC),
            )
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="LEGAL_SEARCH_EXECUTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "act_filter": act_code,
                    "results_count": len(results),
                },
            ),
        )
        session.commit()
        return results

    def get_provision_detail(
        self,
        session: Session,
        actor: ActorContext,
        provision_id: str,
        *,
        incident_date: date | None = None,
    ) -> dict[str, Any]:
        self._authz.authorize(session, actor, Permission.LEGAL_REFERENCE_VIEW)
        LegalUpdateManager.ensure_baseline_loaded(session)
        prov = session.get(LegalProvisionModel, provision_id)
        if prov is None:
            raise NotFoundAppError(
                error_code="LEGAL_PROVISION_NOT_FOUND",
                message="Requested legal provision does not exist in the verified local catalog.",
            )
        act = session.get(LegalActModel, prov.act_id)
        versions = VersionManager.list_versions(session, prov.id)
        selected_ver = VersionManager.resolve_for_date(session, prov.id, incident_date)
        amendments = AmendmentManager.list_for_provision(session, prov.id)
        if act is None or selected_ver is None:
            raise NotFoundAppError(
                error_code="LEGAL_PROVISION_UNVERIFIED",
                message="Legal provision metadata is unavailable or unverified.",
            )
        auth = session.get(LegalSourceAuthorityModel, selected_ver.source_authority_id)
        applicability = ApplicabilityAnalyzer.evaluate(
            act=act,
            version=selected_ver,
            incident_date=incident_date,
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="LEGAL_PROVISION_VIEWED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "provision_id": prov.id,
                    "act_code": act.act_code,
                    "section_number": prov.section_number,
                    "version_identifier": selected_ver.version_identifier,
                },
            ),
        )
        session.commit()
        return {
            "provision": prov,
            "act": act,
            "authority": auth,
            "selected_version": selected_ver,
            "all_versions": versions,
            "amendments": amendments,
            "applicability": applicability,
            "disclaimer": LEGAL_DISCLAIMER,
        }

    def get_package_status(
        self, session: Session, actor: ActorContext
    ) -> list[dict[str, Any]]:
        # Both IO (view library health) and Admin (package manager) can inspect package status.
        if not (
            self._authz.has_permission(actor.role, Permission.LEGAL_REFERENCE_VIEW)
            or self._authz.has_permission(actor.role, Permission.LEGAL_PACKAGE_MANAGE)
        ):
            self._authz.authorize(session, actor, Permission.LEGAL_REFERENCE_VIEW)
        LegalUpdateManager.ensure_baseline_loaded(session)
        pkgs = (
            session.execute(
                select(LegalPackageModel).order_by(LegalPackageModel.installed_at.desc())
            )
            .scalars()
            .all()
        )
        items: list[dict[str, Any]] = []
        for p in pkgs:
            outdated = LegalPackageVerifier.is_outdated(p.source_verified_at)
            items.append(
                {
                    "id": p.id,
                    "package_version": p.package_version,
                    "title": p.title,
                    "created_at_package": p.created_at_package,
                    "source_verified_at": p.source_verified_at,
                    "installed_at": p.installed_at,
                    "manifest_sha256": p.manifest_sha256,
                    "signature_status": p.signature_status,
                    "status": "OUTDATED" if (p.status == "ACTIVE" and outdated) else p.status,
                    "is_outdated": outdated,
                    "provisions_count": p.provisions_count,
                }
            )
        return items

    def install_package(
        self, session: Session, actor: ActorContext, package_payload: dict[str, Any]
    ) -> tuple[LegalPackageModel, dict[str, int]]:
        self._authz.authorize(session, actor, Permission.LEGAL_PACKAGE_MANAGE)
        LegalUpdateManager.ensure_baseline_loaded(session)
        return LegalUpdateManager.install_update_package(
            session, actor, package_payload, audit_service=self._audit
        )

    def generate_case_advisory(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        *,
        question_asked: str,
        selected_facts: list[str],
        legal_topic: str | None = None,
        act_code: str | None = None,
        section_number: str | None = None,
    ) -> list[dict[str, Any]]:
        self._authz.authorize(session, actor, Permission.LEGAL_REFERENCE_VIEW)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        LegalUpdateManager.ensure_baseline_loaded(session)

        self._audit.record(
            session,
            AuditEventInput(
                event_type="CASE_LEGAL_REFERENCE_REQUESTED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={
                    "case_id": case_row.id,
                    "act_code": act_code,
                    "section_number": section_number,
                },
            ),
        )

        created = CaseLegalReferenceService.build_advisory(
            session,
            case_row=case_row,
            actor_id=actor.user_id,
            question_asked=question_asked,
            selected_facts=selected_facts,
            legal_topic=legal_topic,
            act_code=act_code,
            section_number=section_number,
        )
        if not created:
            session.commit()
            raise NotFoundAppError(
                error_code="LEGAL_PROVISION_NOT_FOUND",
                message=(
                    "No verified statutory provision matched the requested section or conduct "
                    "in local authoritative sources; provisions are never invented."
                ),
            )

        for row, _ in created:
            self._audit.record(
                session,
                AuditEventInput(
                    event_type="LEGAL_ADVISORY_GENERATED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "reference_id": row.id,
                        "provision_id": row.provision_id,
                        "provision_version_id": row.provision_version_id,
                    },
                ),
            )
        session.commit()
        return [
            {
                "id": row.id,
                "case_id": row.case_id,
                "provision_id": row.provision_id,
                "provision_version_id": row.provision_version_id,
                "requires_legal_cell_review": row.requires_legal_cell_review,
                "marked_for_review": row.marked_for_review,
                "review_notes": row.review_notes,
                "created_at": row.created_at,
                "advisory": payload,
            }
            for row, payload in created
        ]

    def list_case_references(
        self, session: Session, actor: ActorContext, case_id: str
    ) -> list[dict[str, Any]]:
        self._authz.authorize(session, actor, Permission.LEGAL_REFERENCE_VIEW)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        rows = (
            session.execute(
                select(CaseLegalReferenceModel)
                .where(CaseLegalReferenceModel.case_id == case_row.id)
                .order_by(CaseLegalReferenceModel.created_at.desc())
            )
            .scalars()
            .all()
        )
        return [
            {
                "id": r.id,
                "case_id": r.case_id,
                "provision_id": r.provision_id,
                "provision_version_id": r.provision_version_id,
                "requires_legal_cell_review": r.requires_legal_cell_review,
                "marked_for_review": r.marked_for_review,
                "review_notes": r.review_notes,
                "created_at": r.created_at,
                "advisory": json.loads(r.advisory_payload_json or "{}"),
            }
            for r in rows
        ]

    def mark_reference_for_review(
        self,
        session: Session,
        actor: ActorContext,
        case_id: str,
        reference_id: str,
        *,
        notes: str | None = None,
    ) -> dict[str, Any]:
        self._authz.authorize(session, actor, Permission.LEGAL_REFERENCE_VIEW)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        row = session.execute(
            select(CaseLegalReferenceModel).where(
                CaseLegalReferenceModel.id == reference_id,
                CaseLegalReferenceModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundAppError(
                error_code="CASE_LEGAL_REFERENCE_NOT_FOUND",
                message="Authorized case legal reference was not found.",
            )
        row.marked_for_review = True
        row.review_notes = notes.strip()[:512] if notes else row.review_notes
        self._audit.record(
            session,
            AuditEventInput(
                event_type="LEGAL_REFERENCE_MARKED_REVIEW",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "reference_id": row.id},
            ),
        )
        session.commit()
        return {
            "id": row.id,
            "case_id": row.case_id,
            "provision_id": row.provision_id,
            "provision_version_id": row.provision_version_id,
            "requires_legal_cell_review": row.requires_legal_cell_review,
            "marked_for_review": row.marked_for_review,
            "review_notes": row.review_notes,
            "created_at": row.created_at,
            "advisory": json.loads(row.advisory_payload_json or "{}"),
        }
