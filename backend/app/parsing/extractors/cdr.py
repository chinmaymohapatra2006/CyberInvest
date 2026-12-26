"""CDR tabular extractor supporting provider column variations and provenance."""

from __future__ import annotations

from typing import Any

from app.parsing.contracts import ExtractedRowPayload, TabularRow
from app.parsing.normalization import clean_identifier, normalize_datetime, normalize_phone
from app.parsing.validation import validate_cdr_fields


def _build_row_dict(headers: list[str], row: TabularRow) -> tuple[dict[str, str], dict[str, str]]:
    mapped: dict[str, str] = {}
    for idx, hdr in enumerate(headers):
        mapped[hdr] = row.cells[idx] if idx < len(row.cells) else ""
    return mapped, {f"col_{i + 1}": v for i, v in enumerate(row.cells[len(headers) :])}


def extract_cdr_from_row(
    row: TabularRow,
    *,
    headers: list[str],
    column_map: dict[str, str],
) -> ExtractedRowPayload | None:
    """Extract and validate a single CDR row; returns None only for completely blank rows."""
    if not any(c.strip() for c in row.cells):
        return None

    by_header, overflow = _build_row_dict(headers, row)
    used_headers: set[str] = set()

    def _get(canonical: str) -> str | None:
        hdr = column_map.get(canonical)
        if not hdr:
            return None
        used_headers.add(hdr)
        val = by_header.get(hdr, "").strip()
        return val if val else None

    warnings: list[str] = []
    calling_res = normalize_phone(_get("calling_number"))
    called_res = normalize_phone(_get("called_number"))
    if not calling_res.valid and calling_res.warning:
        warnings.append(calling_res.warning)
    if not called_res.valid and called_res.warning:
        warnings.append(called_res.warning)

    call_date_raw = _get("call_date")
    call_time_raw = _get("call_time")
    call_ts_raw = _get("call_timestamp")
    dt_res = normalize_datetime(call_ts_raw, date_raw=call_date_raw, time_raw=call_time_raw)
    if dt_res.warning:
        warnings.append(dt_res.warning)

    dur_raw = _get("duration_seconds")
    duration_seconds: int | None = None
    if dur_raw is not None:
        try:
            duration_seconds = int(dur_raw)
        except ValueError:
            warnings.append(f"Invalid call duration '{dur_raw[:24]}'.")

    fields: dict[str, Any] = {
        "calling_number_raw": calling_res.raw,
        "calling_number_norm": calling_res.normalized,
        "called_number_raw": called_res.raw,
        "called_number_norm": called_res.normalized,
        "call_date_raw": call_date_raw,
        "call_time_raw": call_time_raw,
        "call_timestamp_raw": dt_res.raw,
        "call_timestamp_utc": dt_res.normalized_utc,
        "duration_seconds": duration_seconds,
        "call_type": _get("call_type"),
        "imei": clean_identifier(_get("imei")),
        "imsi": clean_identifier(_get("imsi")),
        "cell_id": clean_identifier(_get("cell_id")),
        "tower_location": _get("tower_location"),
    }

    extras = {
        hdr: val
        for hdr, val in by_header.items()
        if hdr not in used_headers and val != ""
    }
    extras.update({k: v for k, v in overflow.items() if v != ""})

    verdict = validate_cdr_fields(fields, warnings)
    return ExtractedRowPayload(
        source_row_number=row.row_number,
        source_page_number=None,
        outcome=verdict.outcome,
        validation_rule=verdict.rule,
        validation_notes=verdict.reason,
        normalized_fields=fields,
        extra_fields=extras,
        raw_preview=by_header,
    )
