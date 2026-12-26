"""IPDR tabular extractor with IP/port/session validation and provider extras."""

from __future__ import annotations

from typing import Any

from app.parsing.contracts import ExtractedRowPayload, TabularRow
from app.parsing.normalization import clean_identifier, normalize_datetime, normalize_ip
from app.parsing.validation import validate_ipdr_fields


def extract_ipdr_from_row(
    row: TabularRow,
    *,
    headers: list[str],
    column_map: dict[str, str],
) -> ExtractedRowPayload | None:
    """Extract and validate a single IPDR row."""
    if not any(c.strip() for c in row.cells):
        return None

    by_header = {
        hdr: (row.cells[idx] if idx < len(row.cells) else "")
        for idx, hdr in enumerate(headers)
    }
    used_headers: set[str] = set()

    def _get(canonical: str) -> str | None:
        hdr = column_map.get(canonical)
        if not hdr:
            return None
        used_headers.add(hdr)
        val = by_header.get(hdr, "").strip()
        return val if val else None

    warnings: list[str] = []
    src_ip = normalize_ip(_get("source_ip"))
    dst_ip = normalize_ip(_get("destination_ip"))
    pub_ip = normalize_ip(_get("public_ip"))
    priv_ip = normalize_ip(_get("private_ip"))
    for res in (src_ip, dst_ip, pub_ip, priv_ip):
        if not res.valid and res.warning:
            warnings.append(res.warning)

    def _parse_int(val: str | None, label: str) -> int | None:
        if val is None:
            return None
        try:
            return int(val)
        except ValueError:
            warnings.append(f"Invalid integer for {label}: '{val[:24]}'.")
            return None

    src_port = _parse_int(_get("source_port"), "source_port")
    dst_port = _parse_int(_get("destination_port"), "destination_port")
    vol_bytes = _parse_int(_get("data_volume_bytes"), "data_volume_bytes")

    start_res = normalize_datetime(_get("session_start"))
    end_res = normalize_datetime(_get("session_end"))
    if start_res.warning:
        warnings.append(start_res.warning)
    if end_res.warning:
        warnings.append(end_res.warning)

    sess_dur: int | None = None
    if start_res.normalized_utc and end_res.normalized_utc:
        sess_dur = int((end_res.normalized_utc - start_res.normalized_utc).total_seconds())

    fields: dict[str, Any] = {
        "source_ip_raw": src_ip.raw,
        "source_ip_norm": src_ip.normalized,
        "source_ip_scope": src_ip.scope,
        "destination_ip_raw": dst_ip.raw,
        "destination_ip_norm": dst_ip.normalized,
        "destination_ip_scope": dst_ip.scope,
        "source_port": src_port,
        "destination_port": dst_port,
        "protocol": _get("protocol"),
        "session_start_raw": start_res.raw,
        "session_start_utc": start_res.normalized_utc,
        "session_end_raw": end_res.raw,
        "session_end_utc": end_res.normalized_utc,
        "session_duration_seconds": sess_dur,
        "data_volume_bytes": vol_bytes,
        "public_ip_raw": pub_ip.raw,
        "public_ip_norm": pub_ip.normalized,
        "private_ip_raw": priv_ip.raw,
        "private_ip_norm": priv_ip.normalized,
        "nat_info": _get("nat_info"),
        "account_reference": clean_identifier(_get("account_reference")),
    }
    extras = {
        hdr: val
        for hdr, val in by_header.items()
        if hdr not in used_headers and val != ""
    }

    verdict = validate_ipdr_fields(fields, warnings)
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
