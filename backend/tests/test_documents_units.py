"""Unit tests for document escaping, template injection defense, renderers & storage isolation."""

from __future__ import annotations

import io
import zipfile

import defusedxml.ElementTree as ET
import fitz
import pytest

from app.documents.contracts import REQUIRED_REPORT_DISCLAIMER, DocumentRenderModel, DocumentSection
from app.documents.escaping import (
    assert_no_template_injection,
    sanitize_evidence_text,
    sanitize_output_filename,
)
from app.documents.renderers import render_docx_bytes, render_pdf_bytes, render_txt_bytes
from app.exceptions import ValidationAppError


def test_escaping_template_injection_and_filename_guards() -> None:
    assert sanitize_output_filename("CR/102\\2026", "REPORT", 1, "pdf") == "CyberInvest_CR_102_2026_REPORT_v1.pdf"  # noqa: E501

    with pytest.raises(ValidationAppError):
        sanitize_output_filename("CR-1", "REPORT", 1, "exe")

    for bad in ("{{7*7}}", "{% print 1 %}", "<script>alert(1)</script>", "=cmd|' /C calc'!A0"):
        with pytest.raises(ValidationAppError):
            assert_no_template_injection(bad, field_name="subject")

    # Untrusted evidence text neutralizes template markers while preserving phone numbers
    cleaned = sanitize_evidence_text("Caller +919876543210 wrote {{evil}} & <script>x</script>")
    assert "+919876543210" in cleaned
    assert "{{" not in cleaned
    assert "<script" not in cleaned


def test_pdf_docx_and_txt_renderers_macro_free_and_preserve_tamil() -> None:
    model = DocumentRenderModel(
        document_type="REPORT",
        language="ta",
        template_code="RPT-CASE-INV_TA",
        template_version="1.0.0",
        title="சைபர் குற்ற விசாரணை அறிக்கை — CR-101/2026",
        header_lines=["Case: CR-101/2026 | Phone: +919876543210"],
        sections=[
            DocumentSection(
                key="analysis",
                heading="11. Analysis",
                classification="CALCULATED_STATISTIC",
                paragraphs=["Observed 12 calls totaling 450s [cdr.csv row 3]."],
                source_citations=["[CDR] cdr.csv row 3"],
            ),
            DocumentSection(
                key="disclaimer",
                heading="20. Disclaimer",
                classification="METADATA",
                paragraphs=[REQUIRED_REPORT_DISCLAIMER],
            ),
        ],
        footer_disclaimer=REQUIRED_REPORT_DISCLAIMER,
    )

    pdf_bytes = render_pdf_bytes(model)
    assert pdf_bytes.startswith(b"%PDF-")
    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        full_text = " ".join(
            " ".join(page.get_text() for page in pdf_doc).replace("\xa0", " ").split()
        )
        assert REQUIRED_REPORT_DISCLAIMER in full_text
        assert "+919876543210" in full_text
    finally:
        pdf_doc.close()

    docx_bytes = render_docx_bytes(model)
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zf:
        names = set(zf.namelist())
        assert {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} == names
        # Confirm strictly zero macro binaries exist
        assert not any("vba" in n.lower() or "macro" in n.lower() for n in names)
        xml_root = ET.fromstring(zf.read("word/document.xml"))
        all_xml_text = "".join(xml_root.itertext())
        assert REQUIRED_REPORT_DISCLAIMER in all_xml_text
        assert "+919876543210" in all_xml_text

    txt_bytes = render_txt_bytes(model)
    assert "+919876543210" in txt_bytes.decode("utf-8")
