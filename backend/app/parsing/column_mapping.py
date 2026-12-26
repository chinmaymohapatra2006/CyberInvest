"""Header detection and canonical column-mapping engine.

Purpose:
    Locates the true header row even when telecom providers or banks place
    metadata banner rows above the table, suggests canonical mappings with
    confidence/reason, flags ambiguous mappings, and supports IO overrides.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.parsing.contracts import TabularRow
from app.schemas.evidence import EvidenceClassification

_CLEAN_HEADER_RE = re.compile(r"[^a-z0-9]+")


def _canon(col: str) -> str:
    return _CLEAN_HEADER_RE.sub("_", col.strip().lower()).strip("_")


# Canonical field -> known provider/bank aliases (ordered highest specificity first)
FIELD_ALIASES: dict[EvidenceClassification, dict[str, tuple[str, ...]]] = {
    EvidenceClassification.CDR: {
        "calling_number": (
            "calling_number",
            "calling_no",
            "a_party",
            "a_number",
            "caller_number",
            "caller",
            "msisdn_a",
            "source_number",
        ),
        "called_number": (
            "called_number",
            "called_no",
            "b_party",
            "b_number",
            "callee",
            "msisdn_b",
            "target_number",
        ),
        "call_date": ("call_date", "date", "txn_date"),
        "call_time": ("call_time", "time"),
        "call_timestamp": (
            "call_timestamp",
            "call_date_time",
            "date_time",
            "timestamp",
            "start_time",
        ),
        "duration_seconds": (
            "duration",
            "call_duration",
            "duration_sec",
            "duration_seconds",
            "dur",
        ),
        "call_type": ("call_type", "type", "service_type", "toc"),
        "imei": ("imei", "imei_no", "a_imei"),
        "imsi": ("imsi", "imsi_no", "a_imsi"),
        "cell_id": ("cell_id", "first_cgi", "cgi", "cellid", "tower_id"),
        "tower_location": (
            "tower_location",
            "location",
            "site_address",
            "cell_address",
            "bts_location",
        ),
    },
    EvidenceClassification.IPDR: {
        "source_ip": ("source_ip", "src_ip", "src_ip_address", "private_ip", "nat_src_ip"),
        "destination_ip": ("destination_ip", "dest_ip", "dst_ip", "dst_ip_address"),
        "source_port": ("source_port", "src_port", "sport"),
        "destination_port": ("destination_port", "dest_port", "dst_port", "dport"),
        "protocol": ("protocol", "proto", "ip_protocol"),
        "session_start": ("session_start", "start_time", "session_start_time", "login_time"),
        "session_end": ("session_end", "end_time", "session_end_time", "logout_time"),
        "data_volume_bytes": (
            "data_volume",
            "bytes",
            "total_bytes",
            "volume_bytes",
            "data_volume_bytes",
        ),
        "public_ip": ("public_ip", "translated_ip", "nat_public_ip", "pub_ip"),
        "private_ip": ("private_ip", "internal_ip", "priv_ip"),
        "nat_info": ("nat_info", "nat_port", "port_block", "nat"),
        "account_reference": (
            "account_reference",
            "subscriber_id",
            "user_id",
            "username",
            "msisdn",
        ),
    },
    EvidenceClassification.CAF: {
        "subscriber_name": ("subscriber_name", "customer_name", "name", "full_name"),
        "father_or_spouse_name": (
            "father_name",
            "father_spouse_name",
            "father_or_spouse_name",
            "guardian_name",
        ),
        "dob": ("dob", "date_of_birth", "birth_date"),
        "address": ("address", "permanent_address", "local_address", "billing_address"),
        "id_type": ("id_type", "poi_type", "document_type", "proof_type"),
        "id_number": ("id_number", "poi_number", "document_number", "id_no"),
        "mobile_number": ("mobile_number", "msisdn", "phone_number", "telephone_number"),
        "sim_number": ("sim_number", "sim_no", "imsi"),
        "iccid": ("iccid", "sim_iccid"),
        "imei_at_activation": ("imei", "imei_at_activation", "device_imei"),
        "activation_date": ("activation_date", "date_of_activation", "act_date"),
        "operator_name": ("operator", "operator_name", "tsp", "provider"),
        "circle_name": ("circle", "circle_name", "lsa"),
    },
    EvidenceClassification.BANK: {
        "txn_date": ("txn_date", "transaction_date", "tran_date", "value_date", "date"),
        "txn_time": ("txn_time", "transaction_time", "time"),
        "narration": ("narration", "description", "particulars", "remarks", "transaction_remarks"),
        "debit_amount": (
            "debit",
            "debit_amount",
            "withdrawal",
            "withdrawal_amt",
            "dr_amount",
            "dr",
        ),
        "credit_amount": ("credit", "credit_amount", "deposit", "deposit_amt", "cr_amount", "cr"),
        "amount": ("amount", "txn_amount", "transaction_amount"),
        "dr_cr_indicator": ("dr_cr", "drcr", "cr_dr", "type", "txn_type", "debit_credit"),
        "balance": ("balance", "closing_balance", "running_balance", "available_balance"),
        "currency": ("currency", "ccy"),
        "txn_mode": ("txn_mode", "mode", "channel", "payment_mode"),
        "counterparty_name": ("counterparty", "counterparty_name", "beneficiary", "payee"),
        "account_reference": ("account_no", "account_number", "account_reference", "acct_no"),
        "upi_id": ("upi_id", "vpa"),
        "utr_reference": ("utr", "utr_reference", "rrn", "ref_no", "reference_no", "chq_ref_no"),
    },
}


@dataclass(frozen=True)
class MappingSuggestionResult:
    """Result of scanning preamble rows for headers and proposing column mappings."""

    header_row_index: int
    detected_headers: list[str]
    suggested_mappings: dict[str, str]
    confidence: dict[str, str]
    reasons: dict[str, str]
    ambiguous_fields: list[str]


def detect_headers_and_suggest_mapping(
    rows: list[TabularRow],
    *,
    category: EvidenceClassification,
) -> MappingSuggestionResult:
    """Locate header row (skipping metadata banners) and suggest canonical mappings."""
    if not rows:
        return MappingSuggestionResult(
            header_row_index=1,
            detected_headers=[],
            suggested_mappings={},
            confidence={},
            reasons={},
            ambiguous_fields=[],
        )

    aliases = FIELD_ALIASES.get(category, {})
    all_alias_tokens = {alias for group in aliases.values() for alias in group}

    best_row = rows[0]
    best_score = -1
    for row in rows[:25]:
        non_empty = [c.strip() for c in row.cells if c.strip()]
        if len(non_empty) < 2:
            continue
        score = sum(1 for cell in non_empty if _canon(cell) in all_alias_tokens)
        # Prefer rows with multiple recognized headers; tie-break by more non-empty columns.
        weighted = score * 10 + min(len(non_empty), 9)
        if score > 0 and weighted > best_score:
            best_score = weighted
            best_row = row

    headers = [c.strip() for c in best_row.cells]
    # Deduplicate blank/repeated header labels deterministically for mapping keys
    seen_counts: dict[str, int] = {}
    unique_headers: list[str] = []
    for idx, h in enumerate(headers, start=1):
        label = h or f"col_{idx}"
        count = seen_counts.get(label, 0) + 1
        seen_counts[label] = count
        unique_headers.append(label if count == 1 else f"{label}_{count}")

    suggested: dict[str, str] = {}
    confidence: dict[str, str] = {}
    reasons: dict[str, str] = {}
    ambiguous: list[str] = []

    canon_to_headers: dict[str, list[str]] = {}
    for hdr in unique_headers:
        canon_to_headers.setdefault(_canon(hdr), []).append(hdr)

    for canonical_field, alias_tuple in aliases.items():
        matched_headers: list[str] = []
        match_type = "EXACT"
        for alias in alias_tuple:
            if alias in canon_to_headers:
                matched_headers.extend(canon_to_headers[alias])
        if not matched_headers:
            # Substring fallback (lower confidence)
            for hdr in unique_headers:
                c_hdr = _canon(hdr)
                if any(len(alias) >= 4 and alias in c_hdr for alias in alias_tuple):
                    matched_headers.append(hdr)
                    match_type = "PARTIAL"

        if len(matched_headers) == 1:
            suggested[canonical_field] = matched_headers[0]
            confidence[canonical_field] = "HIGH" if match_type == "EXACT" else "MEDIUM"
            reasons[canonical_field] = (
                f"{match_type.title()} match on header '{matched_headers[0]}'."
            )
        elif len(matched_headers) > 1:
            ambiguous.append(canonical_field)
            confidence[canonical_field] = "LOW"
            reasons[canonical_field] = (
                f"Ambiguous: multiple headers matched ({', '.join(matched_headers)})."
            )

    # Bank-specific ambiguity check: single 'amount' column without dr_cr_indicator.
    if (
        category == EvidenceClassification.BANK
        and "amount" in suggested
        and "debit_amount" not in suggested
        and "credit_amount" not in suggested
        and "dr_cr_indicator" not in suggested
    ):
        ambiguous.append("dr_cr_interpretation")
        reasons["dr_cr_interpretation"] = (
            "Single amount column detected without clear Debit/Credit indicator column."
        )

    return MappingSuggestionResult(
        header_row_index=best_row.row_number,
        detected_headers=unique_headers,
        suggested_mappings=suggested,
        confidence=confidence,
        reasons=reasons,
        ambiguous_fields=list(dict.fromkeys(ambiguous)),
    )
