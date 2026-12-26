"""Case-linked legal reference advisory builder integrating completeness & applicability."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.database.case_models import CaseModel
from app.database.legal_models import (
    CaseLegalReferenceModel,
    LegalActModel,
    LegalProvisionModel,
    LegalProvisionVersionModel,
    LegalSourceAuthorityModel,
)
from app.guidance.completeness import CaseCompletenessAssessor
from app.legal.applicability import ApplicabilityAnalyzer
from app.legal.contracts import LEGAL_CELL_WARNING, LEGAL_DISCLAIMER
from app.legal.provisions_repo import LegalProvisionRepository
from app.legal.search import LegalSearchService
from app.legal.versions import VersionManager

# Deterministic conduct-keyword -> candidate verified (act_code, section_number) mapping.
_CONDUCT_TOPIC_RULES: tuple[tuple[tuple[str, ...], str, str, str], ...] = (
    (
        ("phishing", "impersonation", "spoof", "fake profile", "pretend"),
        "IT_ACT",
        "66D",
        "User-provided scenario mentions online impersonation or phishing.",
    ),
    (
        ("cheating", "fraud", "upi", "bank transfer", "scam", "deceiv"),
        "BNS",
        "318",
        "User-provided scenario mentions cheating or dishonest financial inducement.",
    ),
    (
        ("identity theft", "password", "otp", "pin", "stolen credential"),
        "IT_ACT",
        "66C",
        "User-provided scenario mentions misuse of passwords or unique identifiers.",
    ),
    (
        ("hack", "malware", "unauthorized access", "breach", "compromise"),
        "IT_ACT",
        "66",
        "User-provided scenario mentions unauthorized computer access or damage.",
    ),
    (
        ("extort", "blackmail", "ransom", "threat"),
        "BNS",
        "308",
        "User-provided scenario mentions extortion or threat of injury.",
    ),
    (
        ("electronic record", "cdr", "certificate", "admissib", "hash", "65b"),
        "BSA",
        "63",
        "Reference relates to evidentiary admissibility certificate & hash verification.",
    ),
    (
        ("summons", "notice", "produce", "cdr request", "bank statement request"),
        "BNSS",
        "94",
        "Reference relates to procedural notice/order to produce electronic records.",
    ),
    (
        ("money launder", "laundering", "proceeds of crime", "layering"),
        "PMLA",
        "3",
        "User-provided scenario mentions proceeds of crime or laundering.",
    ),
    (
        ("sim", "kyc", "caf", "subscriber verification"),
        "TELECOM_ACT",
        "3(7)",
        "Reference relates to telecom subscriber KYC verification rules.",
    ),
)


class CaseLegalReferenceService:
    """Generates neutral, structured 10-part legal references scoped to one authorized case."""

    @staticmethod
    def build_advisory(
        session: Session,
        *,
        case_row: CaseModel,
        actor_id: str,
        question_asked: str,
        selected_facts: list[str],
        legal_topic: str | None = None,
        act_code: str | None = None,
        section_number: str | None = None,
        use_case_incident_date: bool = True,
    ) -> list[tuple[CaseLegalReferenceModel, dict[str, Any]]]:
        candidates: list[
            tuple[LegalActModel, LegalProvisionModel, LegalProvisionVersionModel, str]
        ] = []
        inc_date: date | None = case_row.incident_date if use_case_incident_date else None

        # 1. Explicit Act + Section requested
        if act_code and section_number:
            pair = LegalProvisionRepository.find_by_act_code_and_section(
                session, act_code, section_number
            )
            if pair is not None:
                act_obj, prov_obj = pair
                ver_obj = VersionManager.resolve_for_date(session, prov_obj.id, inc_date)
                if ver_obj is not None:
                    candidates.append(
                        (
                            act_obj,
                            prov_obj,
                            ver_obj,
                            f"Explicitly requested by officer: {act_obj.short_name} Sec {prov_obj.section_number}.",  # noqa: E501
                        )
                    )

        # 2. Match explicit conduct keywords or legal topic without inventing provisions
        if not candidates:
            combined_text = " ".join(
                [question_asked, legal_topic or "", *selected_facts]
            ).lower()
            matched_keys: set[tuple[str, str]] = set()
            for triggers, r_act, r_sec, basis in _CONDUCT_TOPIC_RULES:
                if any(t in combined_text for t in triggers):
                    if (r_act, r_sec) in matched_keys:
                        continue
                    pair = LegalProvisionRepository.find_by_act_code_and_section(
                        session, r_act, r_sec
                    )
                    if pair is not None:
                        act_obj, prov_obj = pair
                        ver_obj = VersionManager.resolve_for_date(session, prov_obj.id, inc_date)
                        if ver_obj is not None:
                            matched_keys.add((r_act, r_sec))
                            candidates.append((act_obj, prov_obj, ver_obj, basis))

            if not candidates and (legal_topic or question_asked.strip()):
                search_hits = LegalSearchService.search(
                    session,
                    query=legal_topic or question_asked,
                    act_code=act_code,
                    incident_date=inc_date,
                    limit=3,
                )
                for hit in search_hits:
                    act_obj = session.get(LegalActModel, session.get(LegalProvisionModel, hit.provision_id).act_id)  # type: ignore[arg-type]  # noqa: E501
                    prov_obj = session.get(LegalProvisionModel, hit.provision_id)
                    ver_obj = session.get(LegalProvisionVersionModel, hit.version_id)
                    if act_obj and prov_obj and ver_obj:
                        candidates.append(
                            (
                                act_obj,
                                prov_obj,
                                ver_obj,
                                "Matched keyword/topic in local verified legal catalog.",
                            )
                        )

        completeness = CaseCompletenessAssessor.assess(session, case_row.id)
        now = datetime.now(UTC)
        created_rows: list[tuple[CaseLegalReferenceModel, dict[str, Any]]] = []

        for act_obj, prov_obj, ver_obj, basis in candidates[:5]:
            auth_obj = session.get(LegalSourceAuthorityModel, ver_obj.source_authority_id)
            app_res = ApplicabilityAnalyzer.evaluate(
                act=act_obj,
                version=ver_obj,
                incident_date=inc_date,
                jurisdiction="INDIA",
            )

            missing_info: list[str] = list(app_res.missing_information)
            if completeness.missing_categories:
                missing_info.append(
                    "Unpopulated case evidence categories: "
                    f"{', '.join(completeness.missing_categories)}."
                )
            if completeness.ocr_unreviewed_pages > 0:
                missing_info.append(
                    f"{completeness.ocr_unreviewed_pages} OCR page(s) await IO review."
                )
            if completeness.integrity_warnings_count > 0:
                missing_info.append(
                    f"{completeness.integrity_warnings_count} file integrity warning(s) open."
                )

            facts_to_verify = list(selected_facts) if selected_facts else [
                f"Verify documented incident date ({inc_date.isoformat() if inc_date else 'missing'}).",  # noqa: E501
                "Verify exact statutory ingredients against preserved primary evidence.",
                "Verify subscriber/account attribution before citing any section in a pleading.",
            ]

            advisory_payload: dict[str, Any] = {
                "question_asked": question_asked,
                "relevant_provision": f"{act_obj.short_name} Section {prov_obj.section_number}: {prov_obj.heading}",  # noqa: E501
                "act_and_section": f"{act_obj.act_name} — Section {prov_obj.section_number}",
                "text_or_summary": (
                    ver_obj.statutory_text
                    if ver_obj.is_verbatim_text and ver_obj.statutory_text
                    else ver_obj.summary_text
                ),
                "text_label": (
                    "VERIFIED_STATUTORY_TEXT"
                    if ver_obj.is_verbatim_text and ver_obj.statutory_text
                    else "SYSTEM_CURATED_OFFICIAL_SUMMARY_NOT_VERBATIM"
                ),
                "relevance_basis": (
                    f"{basis} Possible reference only; does not establish an offence or guilt."
                ),
                "facts_requiring_verification": facts_to_verify,
                "missing_information": missing_info,
                "applicable_date_and_version": {
                    "version_identifier": ver_obj.version_identifier,
                    "effective_from": ver_obj.effective_from.isoformat()
                    if ver_obj.effective_from
                    else None,
                    "effective_to": ver_obj.effective_to.isoformat()
                    if ver_obj.effective_to
                    else None,
                    "status_label": app_res.status_label,
                    "applicable_on_incident_date": app_res.applicable_on_incident_date,
                    "explanation": app_res.explanation,
                },
                "official_source": {
                    "authority": auth_obj.name if auth_obj else "Official Authority",
                    "url": ver_obj.official_source_url,
                    "verification_status": ver_obj.verification_status,
                    "verified_at": ver_obj.verified_at.isoformat(),
                },
                "legal_cell_warning": LEGAL_CELL_WARNING,
                "disclaimer": LEGAL_DISCLAIMER,
            }

            row = CaseLegalReferenceModel(
                id=str(uuid.uuid4()),
                case_id=case_row.id,
                provision_id=prov_obj.id,
                provision_version_id=ver_obj.id,
                requested_by_id=actor_id,
                question_asked=question_asked[:512],
                advisory_payload_json=json.dumps(advisory_payload),
                requires_legal_cell_review=app_res.requires_legal_cell_review,
                marked_for_review=app_res.status_label
                in {"PRE_COMMENCEMENT", "POST_REPEAL", "TRANSITIONAL", "INDETERMINATE"},
                created_at=now,
            )
            session.add(row)
            created_rows.append((row, advisory_payload))

        session.flush()
        return created_rows
