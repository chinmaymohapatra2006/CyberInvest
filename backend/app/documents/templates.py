"""Controlled, versioned document templates (English & Tamil) without arbitrary execution."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.document_models import DocumentTemplateModel, DocumentTemplateRevisionModel
from app.documents.contracts import DocumentType
from app.exceptions import ValidationAppError


@dataclass(frozen=True)
class TemplateSpec:
    template_code: str
    document_type: DocumentType
    language: str
    version: str
    name: str
    description: str
    required_fields: tuple[str, ...]
    allowed_formats: tuple[str, ...]
    section_headings: dict[str, str]


_BUILTIN_TEMPLATES: tuple[TemplateSpec, ...] = (
    TemplateSpec(
        template_code="RPT-CASE-INV",
        document_type=DocumentType.REPORT,
        language="en",
        version="1.0.0",
        name="Standard Cybercrime Investigation Report (English)",
        description=(
            "Deterministic 20-section cybercrime investigation report distinguishing observed "
            "facts, calculated statistics, potential indicators, inconsistencies & provenance."
        ),
        required_fields=("investigation_scope",),
        allowed_formats=("PDF", "DOCX"),
        section_headings={
            "header": "INVESTIGATION EXTRACT & ANALYSIS REPORT",
            "case_info": "1–4. Case, Station, District & Incident Details",
            "meta": "5–7. Generation Metadata, Investigating Officer & Scope",
            "inventory": "8. Evidence Inventory",
            "processing": "9. Evidence Processing Summary",
            "extracted": "10. Selected Extracted Source Records",
            "analysis": "11. Deterministic Analysis Statistics",
            "correlations": "12. Temporal & Cross-Record Correlations",
            "indicators": "13. Potential Indicators Requiring Verification",
            "inconsistencies": "14. Data Inconsistencies & Contradictions",
            "gaps": "15. Evidence Gaps & Limitations",
            "steps": "16. Investigation Steps Recorded in System",
            "recommendations": "17. Suggested Next Steps (Recommendations Only)",
            "legal": "17B. Referenced Statutory Provisions (Verified Sources Only)",
            "conclusion": "18. Evidence-Limited Summary Conclusion",
            "provenance": "19. Source References & Cryptographic Provenance",
            "disclaimer": "20. Mandatory Integrity & Evidence Processing Disclaimer",
        },
    ),
    TemplateSpec(
        template_code="RPT-CASE-INV",
        document_type=DocumentType.REPORT,
        language="ta",
        version="1.0.0",
        name="சைபர் குற்ற விசாரணை அறிக்கை (தமிழ் / Tamil)",
        description=(
            "தமிழ் தலைப்புகளுடன் கூடிய சான்று-ஆதார அடிப்படையிலான விசாரணை அறிக்கை; "
            "அனைத்து எண்கள் மற்றும் அடையாளங்கள் மாற்றமின்றி பாதுகாக்கப்படுகின்றன."
        ),
        required_fields=("investigation_scope",),
        allowed_formats=("PDF", "DOCX"),
        section_headings={
            "header": "சைபர் குற்ற விசாரணை அறிக்கை / INVESTIGATION REPORT",
            "case_info": "1–4. வழக்கு, காவல் நிலையம், மாவட்டம் மற்றும் நிகழ்வு விவரங்கள்",
            "meta": "5–7. அறிக்கை நேரம், விசாரணை அதிகாரி மற்றும் நோக்கம்",
            "inventory": "8. சான்று கோப்பு பட்டியல் (Evidence Inventory)",
            "processing": "9. சான்று செயலாக்க சுருக்கம்",
            "extracted": "10. தேர்ந்தெடுக்கப்பட்ட பிரித்தெடுக்கப்பட்ட பதிவுகள்",
            "analysis": "11. கணிதப் பகுப்பாய்வு புள்ளிவிவரங்கள்",
            "correlations": "12. நேர மற்றும் பதிவு தொடர்புகள்",
            "indicators": "13. சரிபார்ப்பு தேவைப்படும் குறியீடுகள்",
            "inconsistencies": "14. தரவு முரண்பாடுகள்",
            "gaps": "15. சான்று இடைவெளிகள் மற்றும் வரம்புகள்",
            "steps": "16. கணினியில் பதிவு செய்யப்பட்ட விசாரணை படிகள்",
            "recommendations": "17. பரிந்துரைக்கப்படும் அடுத்த படிகள்",
            "legal": "17B. சட்ட விதிகள் குறிப்பு (சரிபார்க்கப்பட வேண்டியது)",
            "conclusion": "18. கிடைத்த சான்றுகளின் அடிப்படையிலான முடிவுரை",
            "provenance": "19. மூல சான்று குறிப்புகள் மற்றும் SHA-256 மதிப்புகள்",
            "disclaimer": "20. கட்டாய மறுப்புரை / Mandatory Disclaimer",
        },
    ),
    TemplateSpec(
        template_code="LTR-TELECOM-INFO",
        document_type=DocumentType.OFFICIAL_LETTER,
        language="en",
        version="1.0.0",
        name="Official Information Request Letter — Telecom Operator (English)",
        description="Structured request letter to a Telecom Service Provider requiring verified recipient & reference details.",  # noqa: E501
        required_fields=(
            "recipient_organization",
            "recipient_designation_or_dept",
            "reference_number",
            "subject",
            "request_details",
        ),
        allowed_formats=("PDF", "DOCX"),
        section_headings={
            "header": "OFFICIAL TELECOM INFORMATION REQUEST LETTER",
            "from": "From",
            "to": "To",
            "ref_date": "Reference & Date",
            "subject": "Subject",
            "body": "Request Details & Authorized Identifiers",
            "legal": "Referenced Provisions (Explicitly Selected by Officer)",
            "closing": "Investigating Officer Sign-off",
        },
    ),
    TemplateSpec(
        template_code="LTR-TELECOM-INFO",
        document_type=DocumentType.OFFICIAL_LETTER,
        language="ta",
        version="1.0.0",
        name="தொலைத்தொடர்பு நிறுவனத்திற்கான அதிகாரப்பூர்வ கடிதம் (தமிழ்)",
        description="தொலைத்தொடர்பு சேவை வழங்குநருக்கான தமிழ் அதிகாரப்பூர்வ தகவல் கோரிக்கை கடிதம்.",
        required_fields=(
            "recipient_organization",
            "recipient_designation_or_dept",
            "reference_number",
            "subject",
            "request_details",
        ),
        allowed_formats=("PDF", "DOCX"),
        section_headings={
            "header": "அதிகாரப்பூர்வ தொலைத்தொடர்பு தகவல் கோரிக்கை கடிதம்",
            "from": "அனுப்புநர் / From",
            "to": "பெறுநர் / To",
            "ref_date": "குறிப்பு எண் மற்றும் தேதி / Ref & Date",
            "subject": "பொருள் / Subject",
            "body": "விவரங்கள் மற்றும் அடையாளங்கள் / Request Details",
            "legal": "தேர்ந்தெடுக்கப்பட்ட சட்டப் பிரிவுகள்",
            "closing": "விசாரணை அதிகாரி கையொப்பம்",
        },
    ),
    TemplateSpec(
        template_code="LTR-BANK-INFO",
        document_type=DocumentType.OFFICIAL_LETTER,
        language="en",
        version="1.0.0",
        name="Official Information Request Letter — Bank / Financial Institution (English)",
        description="Structured official bank verification request preserving account & UTR identifiers.",  # noqa: E501
        required_fields=(
            "recipient_organization",
            "recipient_designation_or_dept",
            "reference_number",
            "subject",
            "request_details",
        ),
        allowed_formats=("PDF", "DOCX"),
        section_headings={
            "header": "OFFICIAL BANK / FINANCIAL INSTITUTION REQUEST LETTER",
            "from": "From",
            "to": "To",
            "ref_date": "Reference & Date",
            "subject": "Subject",
            "body": "Account / Transaction Verification Request",
            "legal": "Referenced Provisions (Explicitly Selected by Officer)",
            "closing": "Investigating Officer Sign-off",
        },
    ),
    TemplateSpec(
        template_code="LTR-AUTHORITY-GEN",
        document_type=DocumentType.OFFICIAL_LETTER,
        language="en",
        version="1.0.0",
        name="Official Request Letter — Competent Authority / Intermediary (English)",
        description="Controlled template for official requests to CERT-In, Legal Cell, or intermediaries.",  # noqa: E501
        required_fields=(
            "recipient_organization",
            "recipient_designation_or_dept",
            "reference_number",
            "subject",
            "request_details",
        ),
        allowed_formats=("PDF", "DOCX"),
        section_headings={
            "header": "OFFICIAL COMMUNICATION — COMPETENT AUTHORITY",
            "from": "From",
            "to": "To",
            "ref_date": "Reference & Date",
            "subject": "Subject",
            "body": "Communication Details",
            "legal": "Referenced Provisions (Explicitly Selected by Officer)",
            "closing": "Investigating Officer Sign-off",
        },
    ),
    TemplateSpec(
        template_code="EML-OFFICIAL-DRAFT",
        document_type=DocumentType.EMAIL_DRAFT,
        language="en",
        version="1.0.0",
        name="Official Plain-Text Email Draft (English)",
        description=(
            "Generates an offline plain-text draft for IO review; never sends external mail."
        ),
        required_fields=("recipient_email", "subject", "request_details"),
        allowed_formats=("TXT",),
        section_headings={
            "header": "PLAIN-TEXT EMAIL DRAFT (NOT SENT — OFFLINE ONLY)",
            "headers": "Message Headers",
            "body": "Draft Message Body",
            "closing": "Signature Block",
        },
    ),
    TemplateSpec(
        template_code="EML-OFFICIAL-DRAFT",
        document_type=DocumentType.EMAIL_DRAFT,
        language="ta",
        version="1.0.0",
        name="அதிகாரப்பூர்வ மின்னஞ்சல் வரைவு (தமிழ் / Plain-Text)",
        description="தமிழ் மற்றும் ஆங்கில அடையாளங்களுடன் கூடிய மின்னஞ்சல் வரைவு (அனுப்பப்படாது).",
        required_fields=("recipient_email", "subject", "request_details"),
        allowed_formats=("TXT",),
        section_headings={
            "header": "மின்னஞ்சல் வரைவு / EMAIL DRAFT (OFFLINE ONLY — NOT SENT)",
            "headers": "அனுப்புதல் விவரங்கள் / Message Headers",
            "body": "கடித உரை / Message Body",
            "closing": "கையொப்பம் / Signature",
        },
    ),
)


class TemplateManager:
    """Manages immutable controlled template definitions without filesystem path trust."""

    @staticmethod
    def ensure_builtin_templates(session: Session) -> list[DocumentTemplateModel]:
        now = datetime.now(UTC)
        existing = {
            (row.template_code, row.language, row.version): row
            for row in session.execute(select(DocumentTemplateModel)).scalars().all()
        }
        # Note: table unique constraint is (template_code, version); suffix language into code if needed  # noqa: E501
        by_code_ver = {(r.template_code, r.version): r for r in existing.values()}
        for spec in _BUILTIN_TEMPLATES:
            stored_code = f"{spec.template_code}_{spec.language.upper()}"
            if (stored_code, spec.version) not in by_code_ver:
                row = DocumentTemplateModel(
                    id=str(uuid.uuid4()),
                    template_code=stored_code,
                    document_type=spec.document_type.value,
                    language=spec.language,
                    version=spec.version,
                    name=spec.name,
                    description=spec.description,
                    required_fields_json=json.dumps(list(spec.required_fields)),
                    template_schema_json=json.dumps(
                        {
                            "allowed_formats": list(spec.allowed_formats),
                            "section_headings": spec.section_headings,
                        }
                    ),
                    is_active=True,
                    created_at=now,
                    updated_at=now,
                )
                session.add(row)
                session.flush()
                session.add(
                    DocumentTemplateRevisionModel(
                        id=str(uuid.uuid4()),
                        template_id=row.id,
                        template_code=stored_code,
                        version=spec.version,
                        change_note="Initial controlled builtin template installed.",
                        created_at=now,
                    )
                )
                by_code_ver[(stored_code, spec.version)] = row
        session.flush()
        return list(
            session.execute(
                select(DocumentTemplateModel).order_by(
                    DocumentTemplateModel.document_type.asc(),
                    DocumentTemplateModel.template_code.asc(),
                )
            )
            .scalars()
            .all()
        )

    @staticmethod
    def resolve_template(
        session: Session,
        *,
        template_code: str,
        document_type: str,
        output_format: str,
    ) -> tuple[DocumentTemplateModel, dict[str, Any]]:
        TemplateManager.ensure_builtin_templates(session)
        row = session.execute(
            select(DocumentTemplateModel)
            .where(
                DocumentTemplateModel.template_code == template_code.strip().upper(),
                DocumentTemplateModel.is_active.is_(True),
            )
            .order_by(DocumentTemplateModel.version.desc())
            .limit(1)
        ).scalar_one_or_none()
        if row is None:
            raise ValidationAppError(f"Unknown or inactive template_code '{template_code}'.")
        if row.document_type != document_type:
            raise ValidationAppError(
                f"Template '{row.template_code}' belongs to '{row.document_type}', "
                f"not '{document_type}'."
            )
        schema = json.loads(row.template_schema_json or "{}")
        allowed = schema.get("allowed_formats", [])
        if output_format not in allowed:
            raise ValidationAppError(
                f"Format '{output_format}' is not supported by template '{row.template_code}' "
                f"(allowed: {', '.join(allowed)})."
            )
        return row, schema
