"""CAF extractor for tabular files and text-based PDFs (never invents missing values)."""

from __future__ import annotations

import re
from typing import Any

from app.parsing.contracts import ExtractedRowPayload, PdfPageText, TabularRow
from app.parsing.normalization import clean_identifier, normalize_date_only, normalize_phone
from app.parsing.validation import validate_caf_fields

_CAF_KEY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "subscriber_name",
        re.compile(r"(?im)^(?:subscriber\s*name|customer\s*name|name)\s*[:\-]\s*(.+)$"),
    ),
    (
        "father_or_spouse_name",
        re.compile(r"(?im)^(?:father(?:/spouse)?\s*name|guardian\s*name)\s*[:\-]\s*(.+)$"),
    ),
    ("dob", re.compile(r"(?im)^(?:dob|date\s*of\s*birth)\s*[:\-]\s*(.+)$")),
    ("address", re.compile(r"(?im)^(?:address|permanent\s*address)\s*[:\-]\s*(.+)$")),
    ("id_type", re.compile(r"(?im)^(?:id\s*type|proof\s*type|document\s*type)\s*[:\-]\s*(.+)$")),
    (
        "id_number",
        re.compile(r"(?im)^(?:id\s*(?:no|number)|document\s*(?:no|number))\s*[:\-]\s*(.+)$"),
    ),
    ("mobile_number", re.compile(r"(?im)^(?:mobile\s*(?:no|number)|msisdn)\s*[:\-]\s*(.+)$")),
    ("sim_number", re.compile(r"(?im)^(?:sim\s*(?:no|number)|imsi)\s*[:\-]\s*(.+)$")),
    ("iccid", re.compile(r"(?im)^(?:iccid)\s*[:\-]\s*(.+)$")),
    ("imei_at_activation", re.compile(r"(?im)^(?:imei(?:\s*at\s*activation)?)\s*[:\-]\s*(.+)$")),
    (
        "activation_date",
        re.compile(r"(?im)^(?:activation\s*date|date\s*of\s*activation)\s*[:\-]\s*(.+)$"),
    ),
    ("operator_name", re.compile(r"(?im)^(?:operator(?:\s*name)?|tsp)\s*[:\-]\s*(.+)$")),
    ("circle_name", re.compile(r"(?im)^(?:circle(?:\s*name)?|lsa)\s*[:\-]\s*(.+)$")),
)


def _finalize_caf(
    raw_map: dict[str, str | None],
    *,
    extras: dict[str, Any],
    row_number: int | None,
    page_number: int | None,
    raw_preview: dict[str, Any],
    from_pdf: bool = False,
) -> ExtractedRowPayload:
    warnings: list[str] = []
    mob_res = normalize_phone(raw_map.get("mobile_number"))
    if not mob_res.valid and mob_res.warning:
        warnings.append(mob_res.warning)

    dob_res = normalize_date_only(raw_map.get("dob"))
    if dob_res.warning:
        warnings.append(dob_res.warning)

    act_res = normalize_date_only(raw_map.get("activation_date"))
    if act_res.warning:
        warnings.append(act_res.warning)

    populated = sum(1 for v in raw_map.values() if v)
    is_uncertain = bool(warnings) or (from_pdf and populated < 4)
    if from_pdf and populated < 4:
        warnings.append("Sparse key-value fields extracted from PDF page; marked for IO review.")

    fields: dict[str, Any] = {
        "subscriber_name": raw_map.get("subscriber_name"),
        "father_or_spouse_name": raw_map.get("father_or_spouse_name"),
        "dob_raw": dob_res.raw,
        "dob_norm": dob_res.normalized_date,
        "address": raw_map.get("address"),
        "id_type": raw_map.get("id_type"),
        "id_number": clean_identifier(raw_map.get("id_number")),
        "mobile_number_raw": mob_res.raw,
        "mobile_number_norm": mob_res.normalized,
        "sim_number": clean_identifier(raw_map.get("sim_number")),
        "iccid": clean_identifier(raw_map.get("iccid")),
        "imei_at_activation": clean_identifier(raw_map.get("imei_at_activation")),
        "activation_date_raw": act_res.raw,
        "activation_date_norm": act_res.normalized_date,
        "operator_name": raw_map.get("operator_name"),
        "circle_name": raw_map.get("circle_name"),
        "is_uncertain": is_uncertain,
    }
    verdict = validate_caf_fields(fields, warnings)
    return ExtractedRowPayload(
        source_row_number=row_number,
        source_page_number=page_number,
        outcome=verdict.outcome,
        validation_rule=verdict.rule,
        validation_notes=verdict.reason,
        normalized_fields=fields,
        extra_fields=extras,
        raw_preview=raw_preview,
    )


def extract_caf_from_row(
    row: TabularRow,
    *,
    headers: list[str],
    column_map: dict[str, str],
) -> ExtractedRowPayload | None:
    if not any(c.strip() for c in row.cells):
        return None
    by_header = {
        hdr: (row.cells[idx] if idx < len(row.cells) else "")
        for idx, hdr in enumerate(headers)
    }
    used: set[str] = set()
    raw_map: dict[str, str | None] = {}
    for key, _ in _CAF_KEY_PATTERNS:
        hdr = column_map.get(key)
        if hdr:
            used.add(hdr)
            val = by_header.get(hdr, "").strip()
            raw_map[key] = val if val else None
        else:
            raw_map[key] = None

    extras = {hdr: val for hdr, val in by_header.items() if hdr not in used and val != ""}
    return _finalize_caf(
        raw_map,
        extras=extras,
        row_number=row.row_number,
        page_number=None,
        raw_preview=by_header,
        from_pdf=False,
    )


def extract_caf_from_pdf(page: PdfPageText) -> list[ExtractedRowPayload]:
    """Extract structured CAF fields from a single text-based PDF page."""
    raw_map: dict[str, str | None] = {}
    for key, pattern in _CAF_KEY_PATTERNS:
        m = pattern.search(page.text)
        raw_map[key] = m.group(1).strip() if m and m.group(1).strip() else None

    if not any(raw_map.values()):
        return []

    return [
        _finalize_caf(
            raw_map,
            extras={"page_excerpt_chars": len(page.text)},
            row_number=None,
            page_number=page.page_number,
            raw_preview={
                "page_number": page.page_number,
                "matched_keys": [k for k, v in raw_map.items() if v],
            },
            from_pdf=True,
        )
    ]
