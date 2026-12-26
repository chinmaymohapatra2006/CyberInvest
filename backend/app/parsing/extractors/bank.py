"""Bank statement extractor (decimal-safe arithmetic, flags ambiguous Dr/Cr)."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from app.parsing.contracts import ExtractedRowPayload, PdfPageText, TabularRow
from app.parsing.normalization import (
    clean_identifier,
    normalize_date_only,
    normalize_decimal_amount,
)
from app.parsing.validation import validate_bank_fields

_UPI_RE = re.compile(r"\b([A-Za-z0-9.\-_]{2,64}@[A-Za-z0-9.\-]{2,32})\b")
_UTR_RE = re.compile(r"(?i)\b(?:UTR|RRN|IMPS|NEFT|RTGS)[:/\-\s]*([A-Z0-9]{8,24})\b")
_PDF_BANK_LINE_RE = re.compile(
    r"^\s*(\d{2,4}[/-]\d{1,2}[/-]\d{2,4})\s+(.+?)\s+"
    r"([\d,]+\.\d{2})\s*(DR|CR)?(?:\s+([\d,]+\.\d{2}))?\s*$",
    re.IGNORECASE,
)


def _extract_narration_hints(narration: str | None) -> tuple[str | None, str | None]:
    if not narration:
        return None, None
    upi_m = _UPI_RE.search(narration)
    utr_m = _UTR_RE.search(narration)
    return (upi_m.group(1) if upi_m else None), (utr_m.group(1) if utr_m else None)


def extract_bank_from_row(
    row: TabularRow,
    *,
    headers: list[str],
    column_map: dict[str, str],
) -> ExtractedRowPayload | None:
    """Extract and validate a single tabular bank transaction safely."""
    if not any(c.strip() for c in row.cells):
        return None

    by_header = {
        hdr: (row.cells[idx] if idx < len(row.cells) else "")
        for idx, hdr in enumerate(headers)
    }
    used: set[str] = set()

    def _get(canonical: str) -> str | None:
        hdr = column_map.get(canonical)
        if not hdr:
            return None
        used.add(hdr)
        val = by_header.get(hdr, "").strip()
        return val if val else None

    warnings: list[str] = []
    date_res = normalize_date_only(_get("txn_date"))
    if date_res.warning:
        warnings.append(date_res.warning)

    debit_res = normalize_decimal_amount(_get("debit_amount"))
    credit_res = normalize_decimal_amount(_get("credit_amount"))
    bal_res = normalize_decimal_amount(_get("balance"))
    amt_res = normalize_decimal_amount(_get("amount"))
    for res in (debit_res, credit_res, bal_res, amt_res):
        if not res.valid and res.warning:
            warnings.append(res.warning)

    debit_val: Decimal | None = debit_res.value
    credit_val: Decimal | None = credit_res.value
    dr_cr_ambiguous = False

    # Single Amount column + Dr/Cr indicator (or suffix) resolves only if unambiguous.
    if debit_val is None and credit_val is None and amt_res.value is not None:
        ind_raw = (_get("dr_cr_indicator") or "").strip().upper()
        hint = amt_res.dr_cr_hint
        effective_dir: str | None = None
        if ind_raw in {"DR", "DEBIT", "D", "WITHDRAWAL"} or hint == "DR":
            effective_dir = "DR"
        elif ind_raw in {"CR", "CREDIT", "C", "DEPOSIT"} or hint == "CR":
            effective_dir = "CR"

        if effective_dir == "DR":
            debit_val = abs(amt_res.value)
        elif effective_dir == "CR":
            credit_val = abs(amt_res.value)
        else:
            # Never silently guess whether single Amount is Debit or Credit!
            dr_cr_ambiguous = True
            warnings.append(
                f"Single amount ({amt_res.value}) cannot be unambiguously classified as DR/CR."
            )

    narration = _get("narration")
    upi_from_nar, utr_from_nar = _extract_narration_hints(narration)

    fields: dict[str, Any] = {
        "txn_date_raw": date_res.raw,
        "txn_date_norm": date_res.normalized_date,
        "txn_time_raw": _get("txn_time"),
        "narration": narration,
        "debit_amount": debit_val,
        "credit_amount": credit_val,
        "balance_amount": bal_res.value,
        "currency": _get("currency"),
        "txn_mode": _get("txn_mode"),
        "counterparty_name": _get("counterparty_name"),
        "account_reference": clean_identifier(_get("account_reference")),
        "upi_id": _get("upi_id") or upi_from_nar,
        "utr_reference": clean_identifier(_get("utr_reference")) or utr_from_nar,
        "dr_cr_ambiguous": dr_cr_ambiguous,
    }
    extras = {hdr: val for hdr, val in by_header.items() if hdr not in used and val != ""}
    verdict = validate_bank_fields(fields, warnings)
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


def extract_bank_from_pdf(page: PdfPageText) -> list[ExtractedRowPayload]:
    """Extract bank transaction lines from a text-based PDF page (flags ambiguous Dr/Cr)."""
    results: list[ExtractedRowPayload] = []
    for line in page.text.splitlines():
        m = _PDF_BANK_LINE_RE.match(line)
        if not m:
            continue
        date_str, narration, amt_str, dr_cr, bal_str = m.groups()
        warnings: list[str] = []
        date_res = normalize_date_only(date_str)
        if date_res.warning:
            warnings.append(date_res.warning)
        amt_res = normalize_decimal_amount(amt_str)
        bal_res = normalize_decimal_amount(bal_str) if bal_str else None
        debit_val: Decimal | None = None
        credit_val: Decimal | None = None
        ambiguous = False
        if amt_res.value is not None:
            if dr_cr and dr_cr.upper() == "DR":
                debit_val = amt_res.value
            elif dr_cr and dr_cr.upper() == "CR":
                credit_val = amt_res.value
            else:
                ambiguous = True
                warnings.append("PDF transaction line lacks explicit DR/CR indicator.")

        upi_id, utr_ref = _extract_narration_hints(narration.strip())
        fields: dict[str, Any] = {
            "txn_date_raw": date_res.raw,
            "txn_date_norm": date_res.normalized_date,
            "txn_time_raw": None,
            "narration": narration.strip(),
            "debit_amount": debit_val,
            "credit_amount": credit_val,
            "balance_amount": bal_res.value if bal_res else None,
            "currency": None,
            "txn_mode": None,
            "counterparty_name": None,
            "account_reference": None,
            "upi_id": upi_id,
            "utr_reference": utr_ref,
            "dr_cr_ambiguous": ambiguous,
        }
        verdict = validate_bank_fields(fields, warnings)
        results.append(
            ExtractedRowPayload(
                source_row_number=None,
                source_page_number=page.page_number,
                outcome=verdict.outcome,
                validation_rule=verdict.rule,
                validation_notes=verdict.reason,
                normalized_fields=fields,
                extra_fields={},
                raw_preview={"line": line.strip()[:300]},
            )
        )
    return results
