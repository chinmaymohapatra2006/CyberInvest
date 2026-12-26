"""Safe offline PDF renderer via PyMuPDF with zero JavaScript, external links, or macros."""

from __future__ import annotations

from pathlib import Path

import fitz

from app.documents.contracts import DocumentRenderModel

_TAMIL_FRIENDLY_FONT_PATHS = (
    Path("C:/Windows/Fonts/Nirmala.ttc"),
    Path("C:/Windows/Fonts/arial.ttf"),
)


def _select_font_kwargs() -> tuple[str, str | None]:
    for fp in _TAMIL_FRIENDLY_FONT_PATHS:
        if fp.exists():
            return "f0", str(fp)
    return "helv", None


def render_pdf_bytes(model: DocumentRenderModel) -> bytes:
    """Render deterministic DocumentRenderModel into a clean multi-page PDF without macros/JS."""
    doc = fitz.open()
    fontname, fontfile = _select_font_kwargs()

    margin_x = 45.0
    page_w = 595.0
    page_h = 842.0
    top_y = 48.0
    bottom_y = page_h - 48.0

    def _new_page() -> tuple[fitz.Page, float]:
        p = doc.new_page(width=page_w, height=page_h)
        if fontfile:
            p.insert_font(fontname=fontname, fontfile=fontfile)
        return p, top_y

    def _write_block(
        page: fitz.Page, cur_y: float, text: str, *, fontsize: float = 9.5
    ) -> tuple[fitz.Page, float]:
        # Split overly long blocks across pages cleanly.
        lines = text.splitlines() or [""]
        line_h = fontsize * 1.42
        for raw_line in lines:
            wrapped = _wrap_line(raw_line, max_chars=88 if fontsize <= 10 else 72)
            for chunk in wrapped:
                if cur_y + line_h > bottom_y:
                    page, cur_y = _new_page()
                page.insert_text(
                    fitz.Point(margin_x, cur_y + fontsize),
                    chunk,
                    fontsize=fontsize,
                    fontname=fontname,
                )
                cur_y += line_h
        return page, cur_y + 3.0

    page, cur_y = _new_page()
    page, cur_y = _write_block(page, cur_y, model.title, fontsize=13.0)
    page, cur_y = _write_block(
        page,
        cur_y,
        f"Template: {model.template_code} v{model.template_version} | Language: {model.language}",
        fontsize=8.5,
    )
    for hline in model.header_lines:
        page, cur_y = _write_block(page, cur_y, hline, fontsize=9.0)
    cur_y += 6.0

    for sec in model.sections:
        page, cur_y = _write_block(
            page,
            cur_y,
            f"{sec.heading} [{sec.classification}]",
            fontsize=11.0,
        )
        for para in sec.paragraphs:
            page, cur_y = _write_block(page, cur_y, para, fontsize=9.5)
        for cit in sec.source_citations[:20]:
            page, cur_y = _write_block(page, cur_y, f"  Source: {cit}", fontsize=8.0)
        cur_y += 4.0

    if model.footer_disclaimer:
        cur_y += 6.0
        page, cur_y = _write_block(page, cur_y, model.footer_disclaimer, fontsize=9.0)

    try:
        return bytes(doc.tobytes(deflate=True, garbage=3))
    finally:
        doc.close()


def _wrap_line(text: str, *, max_chars: int = 88) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    words = text.split(" ")
    out: list[str] = []
    cur = ""
    for w in words:
        if len(w) > max_chars:
            if cur:
                out.append(cur)
                cur = ""
            for i in range(0, len(w), max_chars):
                out.append(w[i : i + max_chars])
            continue
        cand = f"{cur} {w}".strip() if cur else w
        if len(cand) <= max_chars:
            cur = cand
        else:
            out.append(cur)
            cur = w
    if cur:
        out.append(cur)
    return out or [""]
