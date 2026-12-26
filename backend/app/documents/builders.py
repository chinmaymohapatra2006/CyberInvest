"""Deterministic content mappers for Reports, Official Letters & Plain-Text Email Drafts."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.database.case_models import CaseModel
from app.database.document_models import DocumentTemplateModel
from app.database.legal_models import LegalActModel, LegalProvisionModel, LegalProvisionVersionModel
from app.documents.contracts import (
    REQUIRED_REPORT_DISCLAIMER,
    SECONDARY_REPORT_DISCLOSURE,
    DocumentRenderModel,
    DocumentSection,
)
from app.documents.escaping import assert_no_template_injection, sanitize_evidence_text
from app.documents.provenance_resolver import ReportProvenanceResolver, ResolvedCaseEvidence
from app.exceptions import ValidationAppError
from app.security import ActorContext

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _clean_fields(raw_fields: dict[str, str]) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    for k, v in raw_fields.items():
        if v is None:
            continue
        assert_no_template_injection(str(v), field_name=k)
        cleaned[k] = sanitize_evidence_text(str(v), max_len=2000)
    return cleaned


def _validate_required(required_fields: list[str], fields: dict[str, str]) -> None:
    missing = [f for f in required_fields if not fields.get(f, "").strip()]
    if missing:
        raise ValidationAppError(
            f"Missing mandatory document field(s): {', '.join(missing)}."
        )


def build_report_model(
    *,
    session: Session,
    case_row: CaseModel,
    actor: ActorContext,
    template: DocumentTemplateModel,
    template_schema: dict[str, Any],
    resolved: ResolvedCaseEvidence,
    fields: dict[str, str],
) -> DocumentRenderModel:
    del session  # uses resolved snapshot cleanly
    clean = _clean_fields(fields)
    required = list(json.loads(template.required_fields_json or "[]"))
    _validate_required(required, clean)
    headings: dict[str, str] = template_schema.get("section_headings", {})
    now_iso = datetime.now(UTC).isoformat()

    sections: list[DocumentSection] = [
        DocumentSection(
            key="case_info",
            heading=headings.get("case_info", "Case Details"),
            classification="OBSERVED_FACT",
            paragraphs=[
                f"Case Number: {case_row.crime_number}",
                f"Case Internal ID: {case_row.id}",
                f"Police Station: {sanitize_evidence_text(case_row.police_station)}",
                f"District: {sanitize_evidence_text(case_row.district)}",
                f"Incident Date: {case_row.incident_date.isoformat()}",
                f"Current Case Status: {case_row.status}",
                f"Description: {sanitize_evidence_text(case_row.description)}",
            ],
        ),
        DocumentSection(
            key="meta",
            heading=headings.get("meta", "Report Scope & Officer"),
            classification="METADATA",
            paragraphs=[
                f"Generated At (UTC): {now_iso}",
                f"Investigating Officer: {sanitize_evidence_text(actor.display_name)} ({actor.username})",  # noqa: E501
                f"Template: {template.template_code} v{template.version}",
                f"Investigation Scope: {clean.get('investigation_scope', '')}",
            ],
        ),
        DocumentSection(
            key="inventory",
            heading=headings.get("inventory", "Evidence Inventory"),
            classification="OBSERVED_FACT",
            paragraphs=(
                [
                    f"{sanitize_evidence_text(f.filename)} [{f.detected_category}/{f.classification}] "  # noqa: E501
                    f"size={f.size_bytes}B integrity={f.integrity_status} "
                    f"sha256={f.baseline_sha256 or 'unhashed'}"
                    for f in resolved.evidence_files
                ]
                if resolved.evidence_files
                else ["No inventoried evidence files matched selection."]
            ),
            source_citations=[
                f"[FILE] {sanitize_evidence_text(f.filename)} (sha256:{(f.baseline_sha256 or '')[:12]}...)"  # noqa: E501
                for f in resolved.evidence_files
            ],
        ),
        DocumentSection(
            key="processing",
            heading=headings.get("processing", "Evidence Processing Summary"),
            classification="OBSERVED_FACT",
            paragraphs=(
                [
                    f"Job {j.id}: status={j.status}, files={j.processed_files}/{j.total_files}, "
                    f"accepted={j.accepted_rows}, warnings={j.accepted_with_warnings_rows}, "
                    f"rejected={j.rejected_rows}"
                    for j in resolved.processing_jobs
                ]
                + [
                    f"OCR Page: {sanitize_evidence_text(p.source_filename)} p.{p.page_number} | "
                    f"PROCESSED EXTRACT (OCR) | engine={p.ocr_engine_name} v{p.ocr_engine_version} | "  # noqa: E501
                    f"confidence={p.confidence_score}% | review={p.review_status}"
                    for p in resolved.ocr_pages
                ]
                or ["No completed parsing or OCR jobs found in case."]
            ),
        ),
    ]

    # Section 10: Relevant extracted records with exact citations
    extracted_lines: list[str] = []
    extracted_cits: list[str] = []
    for c in resolved.cdr_samples[:10]:
        cit = ReportProvenanceResolver.format_parsed_citation(c, "CDR")
        extracted_cits.append(cit)
        extracted_lines.append(
            f"CDR: {sanitize_evidence_text(c.calling_number_norm or c.calling_number_raw)} -> "
            f"{sanitize_evidence_text(c.called_number_norm or c.called_number_raw)} "
            f"@ {c.call_timestamp_utc.isoformat() if c.call_timestamp_utc else 'unknown'} ({c.duration_seconds}s) [{cit}]"  # noqa: E501
        )
    for b in resolved.bank_samples[:10]:
        cit = ReportProvenanceResolver.format_parsed_citation(b, "BANK")
        extracted_cits.append(cit)
        extracted_lines.append(
            f"Bank: date={b.txn_date_norm} debit={b.debit_amount or '0.00'} "
            f"credit={b.credit_amount or '0.00'} utr={sanitize_evidence_text(b.utr_reference)} [{cit}]"  # noqa: E501
        )
    for caf in resolved.caf_samples[:5]:
        cit = ReportProvenanceResolver.format_parsed_citation(caf, "CAF")
        extracted_cits.append(cit)
        extracted_lines.append(
            f"CAF: subscriber={sanitize_evidence_text(caf.subscriber_name)} "
            f"mobile={sanitize_evidence_text(caf.mobile_number_norm)} [{cit}]"
        )
    sections.append(
        DocumentSection(
            key="extracted",
            heading=headings.get("extracted", "Relevant Extracted Records"),
            classification="OBSERVED_FACT",
            paragraphs=extracted_lines or ["Unavailable — no extracted records selected."],
            source_citations=extracted_cits,
        )
    )

    # Separate Analysis by exact FindingCategory
    stat_lines, stat_cits = [], []
    ind_lines, ind_cits = [], []
    inc_lines = []
    for a in resolved.analysis_results:
        base_cit = f"[ANALYSIS:{a.id}] {a.analysis_type} algo v{a.algorithm_version}"
        line = f"{sanitize_evidence_text(a.title)}: {sanitize_evidence_text(a.description)} (Limitation: {sanitize_evidence_text(a.limitations)})"  # noqa: E501
        if a.finding_category in {"OBSERVED_FACT", "CALCULATED_STATISTIC"}:
            stat_lines.append(line)
            stat_cits.append(base_cit)
        elif a.finding_category == "POTENTIAL_INDICATOR":
            ind_lines.append(line)
            ind_cits.append(base_cit)
        elif a.finding_category == "DATA_INCONSISTENCY":
            inc_lines.append(line)

    sections.append(
        DocumentSection(
            key="analysis",
            heading=headings.get("analysis", "Deterministic Analysis Results"),
            classification="CALCULATED_STATISTIC",
            paragraphs=stat_lines or ["No deterministic statistical findings recorded yet."],
            source_citations=stat_cits,
        )
    )
    sections.append(
        DocumentSection(
            key="indicators",
            heading=headings.get("indicators", "Potential Indicators Requiring Verification"),
            classification="POTENTIAL_INDICATOR",
            paragraphs=ind_lines
            or ["No threshold indicators recorded; indicators never constitute proof of guilt."],
            source_citations=ind_cits,
        )
    )

    dq_lines = inc_lines + [
        f"[{d.issue_type}] {sanitize_evidence_text(d.title)}: {sanitize_evidence_text(d.description)} "  # noqa: E501
        f"(reviewed={d.is_reviewed})"
        for d in resolved.dq_issues
    ]
    sections.append(
        DocumentSection(
            key="inconsistencies",
            heading=headings.get("inconsistencies", "Data Inconsistencies"),
            classification="DATA_INCONSISTENCY",
            paragraphs=dq_lines or ["No conflicting records or data inconsistencies recorded."],
        )
    )

    gap_lines = [
        f"[{g.gap_code}/{g.severity}] {sanitize_evidence_text(g.title)}: "
        f"{sanitize_evidence_text(g.description)} (Limit: {sanitize_evidence_text(g.limitations)})"
        for g in resolved.gaps
    ]
    sections.append(
        DocumentSection(
            key="gaps",
            heading=headings.get("gaps", "Evidence Gaps & Limitations"),
            classification="OBSERVED_FACT",
            paragraphs=gap_lines or ["No evidence gaps currently recorded."],
        )
    )

    step_lines = [
        f"{h.occurred_at.isoformat()}: [{h.event_type}] {sanitize_evidence_text(h.summary)}"
        for h in resolved.case_history
    ]
    sections.append(
        DocumentSection(
            key="steps",
            heading=headings.get("steps", "Recorded Investigation Steps"),
            classification="OBSERVED_FACT",
            paragraphs=step_lines or ["Case creation event recorded."],
        )
    )

    rec_lines = [
        f"[{r.priority}/{r.status}] {sanitize_evidence_text(r.title)} ({r.rule_id} v{r.rule_version}) — "  # noqa: E501
        f"{sanitize_evidence_text(r.reason)}"
        for r in resolved.recommendations
    ]
    sections.append(
        DocumentSection(
            key="recommendations",
            heading=headings.get("recommendations", "Suggested Next Steps (Recommendations)"),
            classification="RECOMMENDATION",
            paragraphs=rec_lines or ["No guidance recommendations currently pending."],
        )
    )

    if resolved.legal_references:
        legal_lines: list[str] = []
        for lr in resolved.legal_references:
            adv = json.loads(lr.advisory_payload_json or "{}")
            src = adv.get("official_source", {})
            legal_lines.append(
                f"{sanitize_evidence_text(adv.get('relevant_provision', 'Reference'))} | "
                f"Version={sanitize_evidence_text(adv.get('applicable_date_and_version', {}).get('version_identifier', ''))} | "  # noqa: E501
                f"Source={sanitize_evidence_text(src.get('url', ''))} | Requires Legal Cell verification."  # noqa: E501
            )
        sections.append(
            DocumentSection(
                key="legal",
                heading=headings.get("legal", "Referenced Legal Provisions"),
                classification="LEGAL_REFERENCE",
                paragraphs=legal_lines,
            )
        )

    sections.append(
        DocumentSection(
            key="conclusion",
            heading=headings.get("conclusion", "Evidence-Limited Conclusion"),
            classification="OBSERVED_FACT",
            paragraphs=[
                (
                    f"Based solely on {len(resolved.evidence_files)} inventoried file(s), "
                    f"{len(resolved.cdr_samples)} sampled CDR row(s), "
                    f"{len(resolved.bank_samples)} sampled bank row(s), and "
                    f"{len(resolved.analysis_results)} deterministic analysis result(s), "
                    "no automated determination of guilt or liability is made. All indicators "
                    "require independent Investigating Officer verification on originals."
                )
            ],
        )
    )

    sections.append(
        DocumentSection(
            key="disclaimer",
            heading=headings.get("disclaimer", "Disclaimer"),
            classification="METADATA",
            paragraphs=[REQUIRED_REPORT_DISCLAIMER, SECONDARY_REPORT_DISCLOSURE],
        )
    )

    return DocumentRenderModel(
        document_type="REPORT",
        language=template.language,
        template_code=template.template_code,
        template_version=template.version,
        title=f"{headings.get('header', 'INVESTIGATION REPORT')} — {case_row.crime_number}",
        header_lines=[
            f"Case: {case_row.crime_number} | Station: {sanitize_evidence_text(case_row.police_station)} | District: {sanitize_evidence_text(case_row.district)}",  # noqa: E501
            f"Source Snapshot Fingerprint: {resolved.source_fingerprint_sha256[:16]}...",
        ],
        sections=sections,
        footer_disclaimer=REQUIRED_REPORT_DISCLAIMER,
        source_fingerprint_sha256=resolved.source_fingerprint_sha256,
    )


def _fetch_verified_legal_snippets(
    session: Session, legal_ref_ids: list[str], case_id: str
) -> list[str]:
    if not legal_ref_ids:
        return []
    from app.database.legal_models import CaseLegalReferenceModel

    out: list[str] = []
    for ref_id in legal_ref_ids:
        clr = session.get(CaseLegalReferenceModel, ref_id)
        if clr is None or clr.case_id != case_id:
            raise ValidationAppError(
                f"Selected legal reference '{ref_id}' does not belong to authorized case."
            )
        prov = session.get(LegalProvisionModel, clr.provision_id)
        ver = session.get(LegalProvisionVersionModel, clr.provision_version_id)
        act = session.get(LegalActModel, prov.act_id) if prov else None
        if act and prov and ver:
            out.append(
                f"{act.short_name} Section {prov.section_number} ({prov.heading}) "
                f"[Version {ver.version_identifier}; Source: {ver.official_source_url}]"
            )
    return out


def build_letter_model(
    *,
    session: Session,
    case_row: CaseModel,
    actor: ActorContext,
    template: DocumentTemplateModel,
    template_schema: dict[str, Any],
    resolved: ResolvedCaseEvidence,
    fields: dict[str, str],
    sensitive_identifiers_confirmed: bool,
    selected_legal_reference_ids: list[str],
) -> DocumentRenderModel:
    clean = _clean_fields(fields)
    required = list(json.loads(template.required_fields_json or "[]"))
    _validate_required(required, clean)
    headings: dict[str, str] = template_schema.get("section_headings", {})

    sens_id = clean.get("sensitive_identifier", "").strip()
    if sens_id and not sensitive_identifiers_confirmed:
        raise ValidationAppError(
            "Explicit confirmation (sensitive_identifiers_confirmed=true) is required before "
            "embedding phone/account/UTR identifiers in an official letter."
        )

    legal_lines = _fetch_verified_legal_snippets(
        session, selected_legal_reference_ids, case_row.id
    )
    letter_date = clean.get("letter_date") or datetime.now(UTC).date().isoformat()
    contact_line = clean.get("officer_contact") or "(Officer contact not configured)"

    body_lines = [
        f"Case Crime No.: {case_row.crime_number} ({sanitize_evidence_text(case_row.police_station)}, {sanitize_evidence_text(case_row.district)})",  # noqa: E501
        f"Request Details: {clean['request_details']}",
    ]
    if sens_id and sensitive_identifiers_confirmed:
        body_lines.append(f"Authorized Identifier Reference: {sens_id}")
    if clean.get("date_range"):
        body_lines.append(f"Applicable Date Range: {clean['date_range']}")

    sections = [
        DocumentSection(
            key="from",
            heading=headings.get("from", "From"),
            classification="METADATA",
            paragraphs=[
                f"{sanitize_evidence_text(actor.display_name)} (Investigating Officer)",
                f"Police Station: {sanitize_evidence_text(case_row.police_station)}",
                f"District: {sanitize_evidence_text(case_row.district)}",
                f"Contact: {contact_line}",
            ],
        ),
        DocumentSection(
            key="to",
            heading=headings.get("to", "To"),
            classification="METADATA",
            paragraphs=[
                clean["recipient_designation_or_dept"],
                clean["recipient_organization"],
                clean.get("recipient_address") or "(Recipient address not provided by IO)",
            ],
        ),
        DocumentSection(
            key="ref_date",
            heading=headings.get("ref_date", "Reference & Date"),
            classification="METADATA",
            paragraphs=[
                f"Reference No.: {clean['reference_number']}",
                f"Letter Date: {letter_date}",
            ],
        ),
        DocumentSection(
            key="subject",
            heading=headings.get("subject", "Subject"),
            classification="METADATA",
            paragraphs=[clean["subject"]],
        ),
        DocumentSection(
            key="body",
            heading=headings.get("body", "Request Details"),
            classification="OBSERVED_FACT",
            paragraphs=body_lines,
        ),
        DocumentSection(
            key="legal",
            heading=headings.get("legal", "Referenced Provisions"),
            classification="LEGAL_REFERENCE",
            paragraphs=legal_lines
            or ["No statutory sections selected; verify legal authority before dispatch."],
        ),
        DocumentSection(
            key="closing",
            heading=headings.get("closing", "Sign-off"),
            classification="METADATA",
            paragraphs=[
                f"Investigating Officer: {sanitize_evidence_text(actor.display_name)}",
                "Generated for human review and manual dispatch only.",
            ],
        ),
    ]

    return DocumentRenderModel(
        document_type="OFFICIAL_LETTER",
        language=template.language,
        template_code=template.template_code,
        template_version=template.version,
        title=f"{headings.get('header', 'OFFICIAL LETTER')} — {clean['reference_number']}",
        header_lines=[f"Case: {case_row.crime_number} | Ref: {clean['reference_number']}"],
        sections=sections,
        footer_disclaimer=None,  # Prompt 12 Rule: Do NOT put report extract disclaimer in letters.
        source_fingerprint_sha256=resolved.source_fingerprint_sha256,
    )


def build_email_draft_model(
    *,
    case_row: CaseModel,
    actor: ActorContext,
    template: DocumentTemplateModel,
    template_schema: dict[str, Any],
    resolved: ResolvedCaseEvidence,
    fields: dict[str, str],
    sensitive_identifiers_confirmed: bool,
    include_confidential_case_details: bool,
) -> DocumentRenderModel:
    clean = _clean_fields(fields)
    required = list(json.loads(template.required_fields_json or "[]"))
    _validate_required(required, clean)
    if not _EMAIL_RE.match(clean["recipient_email"]):
        raise ValidationAppError("Invalid recipient_email format.")

    sens_id = clean.get("sensitive_identifier", "").strip()
    if (sens_id or include_confidential_case_details) and not sensitive_identifiers_confirmed:
        raise ValidationAppError(
            "Explicit confirmation (sensitive_identifiers_confirmed=true) is required before "
            "including confidential case details or identifiers in an email draft."
        )

    headings: dict[str, str] = template_schema.get("section_headings", {})
    greeting = clean.get("greeting") or "Dear Sir/Madam,"
    body_lines = [
        greeting,
        "",
        f"Case Reference: {case_row.crime_number} ({sanitize_evidence_text(case_row.police_station)})",  # noqa: E501
        clean["request_details"],
    ]
    if include_confidential_case_details and sensitive_identifiers_confirmed:
        body_lines.append(f"Case Summary: {sanitize_evidence_text(case_row.description)}")
    if sens_id and sensitive_identifiers_confirmed:
        body_lines.append(f"Authorized Identifier Reference: {sens_id}")

    closing = clean.get("closing") or "Yours faithfully,"
    sections = [
        DocumentSection(
            key="headers",
            heading=headings.get("headers", "Message Headers"),
            classification="METADATA",
            paragraphs=[
                f"To: {clean['recipient_email']}",
                f"Subject: {clean['subject']}",
                "Transport Status: OFFLINE DRAFT ONLY (never transmitted automatically)",
            ],
        ),
        DocumentSection(
            key="body",
            heading=headings.get("body", "Draft Body"),
            classification="METADATA",
            paragraphs=body_lines,
        ),
        DocumentSection(
            key="closing",
            heading=headings.get("closing", "Signature"),
            classification="METADATA",
            paragraphs=[
                closing,
                f"{sanitize_evidence_text(actor.display_name)}",
                f"Investigating Officer, {sanitize_evidence_text(case_row.police_station)}, {sanitize_evidence_text(case_row.district)}",  # noqa: E501
            ],
        ),
    ]

    return DocumentRenderModel(
        document_type="EMAIL_DRAFT",
        language=template.language,
        template_code=template.template_code,
        template_version=template.version,
        title=f"{headings.get('header', 'EMAIL DRAFT')} — {clean['subject']}",
        header_lines=[f"To: {clean['recipient_email']} | Case: {case_row.crime_number}"],
        sections=sections,
        footer_disclaimer=None,  # Prompt 12 Rule: Do NOT place report extract disclaimer in emails.
        source_fingerprint_sha256=resolved.source_fingerprint_sha256,
    )
