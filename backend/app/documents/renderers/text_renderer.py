"""Safe offline plain-text email draft renderer."""

from __future__ import annotations

from app.documents.contracts import DocumentRenderModel


def render_txt_bytes(model: DocumentRenderModel) -> bytes:
    """Render plain-text draft cleanly with zero HTML, scripts, or transport side effects."""
    lines: list[str] = [
        f"=== {model.title} ===",
        f"Template: {model.template_code} v{model.template_version} ({model.language})",
        "",
        *model.header_lines,
        "",
    ]
    for sec in model.sections:
        lines.append(f"--- {sec.heading} ---")
        lines.extend(sec.paragraphs)
        if sec.source_citations:
            lines.append("Sources: " + "; ".join(sec.source_citations))
        lines.append("")

    if model.footer_disclaimer:
        lines.append("---")
        lines.append(model.footer_disclaimer)

    return "\r\n".join(lines).encode("utf-8")
