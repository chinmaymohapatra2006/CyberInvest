"""Controlled offline baseline loading & Admin-authorized verified package installer."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import AuditEventInput, AuditService
from app.database.legal_models import LegalPackageModel, LegalVerificationRecordModel
from app.exceptions import ConflictAppError, ValidationAppError
from app.legal.acts_repo import LegalActRepository
from app.legal.amendments import AmendmentManager
from app.legal.baseline_seed import build_baseline_legal_package
from app.legal.package_security import LegalPackageVerifier, compute_provision_sha256
from app.legal.provisions_repo import LegalProvisionRepository
from app.legal.sources import LegalSourceRegistry
from app.legal.versions import VersionManager
from app.security import ActorContext


def _parse_date(val: str | None) -> date | None:
    if not val:
        return None
    return date.fromisoformat(val.strip())


def _parse_dt(val: str | None) -> datetime:
    if not val:
        return datetime.now(UTC)
    dt = datetime.fromisoformat(val.strip())
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class LegalUpdateManager:
    """Installs integrity-verified legal packages preserving full amendment history."""

    @staticmethod
    def ensure_baseline_loaded(session: Session) -> LegalPackageModel:
        existing_any = (
            session.execute(
                select(LegalPackageModel).order_by(LegalPackageModel.installed_at.desc()).limit(1)
            )
            .scalars()
            .first()
        )
        if existing_any is not None:
            return existing_any
        pkg = build_baseline_legal_package()
        return LegalUpdateManager._install_verified_dict(
            session, pkg, installed_by_id=None, audit_service=None
        )

    @staticmethod
    def install_update_package(
        session: Session,
        actor: ActorContext,
        package_payload: dict[str, Any],
        *,
        audit_service: AuditService | None = None,
    ) -> tuple[LegalPackageModel, dict[str, int]]:
        audit = audit_service or AuditService()
        verify_res = LegalPackageVerifier.verify_package(package_payload)
        if not verify_res.valid:
            audit.record(
                session,
                AuditEventInput(
                    event_type="LEGAL_PACKAGE_VERIFY_FAILED",
                    result="DENIED",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "package_version": verify_res.package_version,
                        "error_count": len(verify_res.errors),
                    },
                ),
            )
            session.commit()
            raise ValidationAppError(
                f"Legal package verification failed: {'; '.join(verify_res.errors[:3])}"
            )

        pkg_ver = str(package_payload["package_version"]).strip()
        dup = session.execute(
            select(LegalPackageModel).where(LegalPackageModel.package_version == pkg_ver)
        ).scalar_one_or_none()
        if dup is not None:
            raise ConflictAppError(
                error_code="DUPLICATE_LEGAL_PACKAGE",
                message=f"Legal package version '{pkg_ver}' is already installed.",
            )

        installed, stats = LegalUpdateManager._install_verified_with_stats(
            session,
            package_payload,
            installed_by_id=actor.user_id,
            audit_service=audit,
            actor=actor,
        )
        return installed, stats

    @staticmethod
    def _install_verified_dict(
        session: Session,
        package_payload: dict[str, Any],
        *,
        installed_by_id: str | None,
        audit_service: AuditService | None,
    ) -> LegalPackageModel:
        pkg, _ = LegalUpdateManager._install_verified_with_stats(
            session,
            package_payload,
            installed_by_id=installed_by_id,
            audit_service=audit_service,
            actor=None,
        )
        return pkg

    @staticmethod
    def _install_verified_with_stats(
        session: Session,
        package_payload: dict[str, Any],
        *,
        installed_by_id: str | None,
        audit_service: AuditService | None,
        actor: ActorContext | None,
    ) -> tuple[LegalPackageModel, dict[str, int]]:
        authorities = LegalSourceRegistry.ensure_default_authorities(session)
        verify_res = LegalPackageVerifier.verify_package(package_payload)
        if not verify_res.valid:
            raise ValidationAppError("; ".join(verify_res.errors))

        prev_active = (
            session.execute(select(LegalPackageModel).where(LegalPackageModel.status == "ACTIVE"))
            .scalars()
            .all()
        )
        prev_versions = [p.package_version for p in prev_active]
        for old in prev_active:
            old.status = "SUPERSEDED"

        verified_dt = _parse_dt(str(package_payload["source_verified_at"]))
        pkg_status = "OUTDATED" if LegalPackageVerifier.is_outdated(verified_dt) else "ACTIVE"
        pkg_row = LegalPackageModel(
            id=str(uuid.uuid4()),
            package_version=str(package_payload["package_version"]).strip(),
            title=str(package_payload["title"]).strip(),
            created_at_package=_parse_dt(str(package_payload["created_at"])),
            source_verified_at=verified_dt,
            installed_at=datetime.now(UTC),
            installed_by_id=installed_by_id,
            manifest_sha256=verify_res.computed_manifest_sha256 or ("0" * 64),
            signature_status="SHA256_SEAL_VERIFIED",
            status=pkg_status,
            provisions_count=len(package_payload["provisions"]),
            metadata_json=json.dumps({"previous_versions": prev_versions}),
        )
        session.add(pkg_row)
        session.flush()

        act_map: dict[str, Any] = {}
        for act_item in package_payload["acts"]:
            auth = authorities.get(str(act_item.get("authority_code", "INDIA_CODE")))
            if auth is None:
                auth = authorities["INDIA_CODE"]
            act_row = LegalActRepository.upsert_act(
                session,
                act_code=str(act_item["act_code"]),
                act_name=str(act_item["act_name"]),
                short_name=str(act_item["short_name"]),
                act_number=act_item.get("act_number"),
                enactment_year=int(act_item["enactment_year"]),
                commencement_date=_parse_date(act_item.get("commencement_date")),
                repealed_date=_parse_date(act_item.get("repealed_date")),
                repeals_act_code=act_item.get("repeals_act_code"),
                status=str(act_item.get("status", "IN_FORCE")),
                source_authority_id=auth.id,
                official_url=str(act_item["official_url"]),
            )
            act_map[act_row.act_code] = act_row

        added_provs = 0
        new_versions = 0
        unchanged_duplicates = 0

        for p_item in package_payload["provisions"]:
            act_code = str(p_item["act_code"]).strip().upper()
            act_obj = act_map.get(act_code) or LegalActRepository.get_by_code(session, act_code)
            if act_obj is None:
                raise ValidationAppError(f"Unknown act_code '{act_code}' in provision entry.")

            prov_obj, prov_created = LegalProvisionRepository.get_or_create(
                session,
                act_id=act_obj.id,
                section_number=str(p_item["section_number"]),
                heading=str(p_item["heading"]),
                topic_tags=list(p_item.get("topic_tags", [])),
                keywords=str(p_item.get("keywords", "")),
                repealed_or_superseded=bool(p_item.get("repealed_or_superseded", False)),
            )
            if prov_created:
                added_provs += 1

            auth = authorities.get(str(p_item.get("authority_code", "INDIA_CODE")))
            if auth is None:
                auth = authorities["INDIA_CODE"]

            ver_obj, ver_created, prev_ver_id = VersionManager.create_version_if_changed(
                session,
                provision=prov_obj,
                version_identifier=str(p_item["version_identifier"]),
                package_id=pkg_row.id,
                statutory_text=p_item.get("statutory_text"),
                is_verbatim_text=bool(p_item.get("is_verbatim_text", False)),
                summary_text=str(p_item["summary_text"]),
                effective_from=_parse_date(p_item.get("effective_from")),
                effective_to=_parse_date(p_item.get("effective_to")),
                amendment_note=p_item.get("amendment_note"),
                verification_status=str(p_item.get("verification_status", "UNVERIFIED")),
                verified_at=verified_dt,
                official_source_url=str(p_item["official_source_url"]),
                source_authority_id=auth.id,
                provision_sha256=compute_provision_sha256(p_item),
                is_current=True,
            )
            if ver_created:
                new_versions += 1
                session.add(
                    LegalVerificationRecordModel(
                        id=str(uuid.uuid4()),
                        provision_version_id=ver_obj.id,
                        verified_by=auth.name,
                        authority_url=str(p_item["official_source_url"]),
                        verification_status=ver_obj.verification_status,
                        notes=f"Installed via verified package {pkg_row.package_version}.",
                        verified_at=verified_dt,
                    )
                )
                if prev_ver_id is not None:
                    AmendmentManager.record_amendment(
                        session,
                        provision_id=prov_obj.id,
                        from_version_id=prev_ver_id,
                        to_version_id=ver_obj.id,
                        amending_act_or_gazette=str(
                            p_item.get("amendment_note") or pkg_row.package_version
                        ),
                        effective_date=_parse_date(p_item.get("effective_from")),
                        change_summary=(
                            f"Updated via package {pkg_row.package_version} "
                            f"to {ver_obj.version_identifier}."
                        ),
                    )
            else:
                unchanged_duplicates += 1

        if audit_service and actor:
            audit_service.record(
                session,
                AuditEventInput(
                    event_type="LEGAL_PACKAGE_INSTALLED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "package_version": pkg_row.package_version,
                        "provisions_added": added_provs,
                        "new_versions": new_versions,
                        "unchanged_duplicates": unchanged_duplicates,
                    },
                ),
            )
            if prev_versions:
                audit_service.record(
                    session,
                    AuditEventInput(
                        event_type="LEGAL_PACKAGE_VERSION_CHANGED",
                        result="SUCCESS",
                        actor_id=actor.user_id,
                        actor_role=actor.role.value,
                        metadata={
                            "previous_versions": prev_versions,
                            "new_version": pkg_row.package_version,
                        },
                    ),
                )
        session.commit()
        return pkg_row, {
            "provisions_added": added_provs,
            "new_versions": new_versions,
            "unchanged_duplicates": unchanged_duplicates,
        }
