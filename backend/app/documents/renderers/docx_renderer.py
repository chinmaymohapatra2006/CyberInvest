"""Macro-free pure Python OOXML (.docx) renderer using XML escaping and ZIP packaging."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

from app.documents.contracts import DocumentRenderModel

_CONTENT_TYPES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'  # noqa: E501
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'  # noqa: E501
    "</Types>"
)

_RELS_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    "</Relationships>"
)


def _para_xml(text: str, *, bold: bool = False) -> str:
    safe_text = escape(text)
    rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    return f'<w:p><w:r>{rpr}<w:t xml:space="preserve">{safe_text}</w:t></w:r></w:p>'


def render_docx_bytes(model: DocumentRenderModel) -> bytes:
    """Build valid OOXML .docx bytes cleanly with zero macros, scripts, or external rels."""
    paragraphs: list[str] = [
        _para_xml(model.title, bold=True),
        _para_xml(
            f"Template: {model.template_code} v{model.template_version} "
            f"| Language: {model.language}"
        ),
    ]
    for hline in model.header_lines:
        paragraphs.append(_para_xml(hline))
    paragraphs.append(_para_xml(""))

    for sec in model.sections:
        paragraphs.append(_para_xml(f"{sec.heading} [{sec.classification}]", bold=True))
        for p in sec.paragraphs:
            paragraphs.append(_para_xml(p))
        for cit in sec.source_citations[:20]:
            paragraphs.append(_para_xml(f"Source: {cit}"))
        paragraphs.append(_para_xml(""))

    if model.footer_disclaimer:
        paragraphs.append(_para_xml("IMPORTANT NOTICE", bold=True))
        paragraphs.append(_para_xml(model.footer_disclaimer))

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(paragraphs)}<w:sectPr/></w:body>"
        "</w:document>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _CONTENT_TYPES_XML.encode("utf-8"))
        zf.writestr("_rels/.rels", _RELS_XML.encode("utf-8"))
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
    return buf.getvalue()
