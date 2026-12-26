"""Deterministic CDR<->Bank, IPDR<->Case, and Authorized Cross-Case correlation engines."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.analysis.contracts import (
    AnalysisFinding,
    AnalysisSourceRef,
    FindingCategory,
    as_utc,
    normalize_phone_identifier,
)
from app.analysis.data_access import BankRow, CafRow, CdrRow, IpdrRow
from app.analysis.provenance import build_source_ref, deduplicate_source_refs
from app.analysis.validation import fmt_decimal
from app.database.case_models import CaseModel

_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?")


def _parse_bank_datetime_utc(row: BankRow) -> tuple[datetime | None, bool]:
    """Return (timestamp_utc, has_explicit_time). Never fabricates missing clock time."""
    if row.txn_date_norm is None:
        return None, False
    if row.txn_time_raw and row.txn_time_raw.strip():
        m = _TIME_RE.match(row.txn_time_raw.strip())
        if m:
            hh, mm, ss = int(m.group(1)), int(m.group(2)), int(m.group(3) or "0")
            if 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59:
                return (
                    datetime(
                        row.txn_date_norm.year,
                        row.txn_date_norm.month,
                        row.txn_date_norm.day,
                        hh,
                        mm,
                        ss,
                        tzinfo=UTC,
                    ),
                    True,
                )
    return (
        datetime(
            row.txn_date_norm.year,
            row.txn_date_norm.month,
            row.txn_date_norm.day,
            0,
            0,
            0,
            tzinfo=UTC,
        ),
        False,
    )


def correlate_cdr_and_bank(
    cdr_rows: list[CdrRow],
    bank_rows: list[BankRow],
    *,
    case_number: str | None = None,
    window_minutes: int = 30,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Identify temporal overlaps between CDR calls and bank transactions within window_minutes."""
    params = {"window_minutes": window_minutes}
    if not cdr_rows or not bank_rows:
        return (
            [
                AnalysisFinding(
                    result_key="cdr_bank_correlation_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="Insufficient CDR or Bank Records for Temporal Correlation",
                    description=(
                        "Temporal correlation requires at least one CDR and one bank record."
                    ),
                    method_description="Time-window delta comparison between CDR and Bank rows.",
                    parameters=params,
                    result_payload={"matches": [], "match_count": 0},
                    limitations="One or both evidence datasets contained zero records.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    window_sec = window_minutes * 60
    timed_cdrs = [(as_utc(c.call_timestamp_utc), c) for c in cdr_rows if c.call_timestamp_utc]
    matches: list[dict[str, Any]] = []
    date_only_matches: list[dict[str, Any]] = []
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    for b_row in bank_rows:
        b_dt, has_time = _parse_bank_datetime_utc(b_row)
        if b_dt is None:
            continue
        amt = max(b_row.debit_amount or Decimal("0.00"), b_row.credit_amount or Decimal("0.00"))
        direction = "CREDIT" if (b_row.credit_amount or Decimal("0.00")) >= (b_row.debit_amount or Decimal("0.00")) else "DEBIT"  # noqa: E501

        for c_dt, c_row in timed_cdrs:
            assert c_dt is not None
            if has_time:
                diff_sec = int((c_dt - b_dt).total_seconds())
                if abs(diff_sec) <= window_sec:
                    input_ids.extend([c_row.id, b_row.id])
                    if len(refs) < 250:
                        refs.append(c_row.to_source_ref(case_number))
                        refs.append(b_row.to_source_ref(case_number))
                    matches.append(
                        {
                            "call_timestamp_utc": c_dt.isoformat(),
                            "transaction_timestamp_utc": b_dt.isoformat(),
                            "time_difference_seconds": diff_sec,
                            "calling_number": c_row.calling_number_norm or c_row.calling_number_raw,
                            "called_number": c_row.called_number_norm or c_row.called_number_raw,
                            "transaction_direction": direction,
                            "transaction_amount": fmt_decimal(amt),
                            "transaction_reference": b_row.utr_reference or b_row.upi_id,
                            "cdr_source": f"{c_row.source_filename}#row{c_row.source_row_number}",
                            "bank_source": f"{b_row.source_filename}#row{b_row.source_row_number}",
                            "date_only_precision": False,
                        }
                    )
            elif c_dt.date() == b_dt.date():
                input_ids.extend([c_row.id, b_row.id])
                if len(refs) < 250:
                    refs.append(c_row.to_source_ref(case_number))
                    refs.append(b_row.to_source_ref(case_number))
                date_only_matches.append(
                    {
                        "call_timestamp_utc": c_dt.isoformat(),
                        "transaction_date": b_dt.date().isoformat(),
                        "time_difference_seconds": None,
                        "calling_number": c_row.calling_number_norm or c_row.calling_number_raw,
                        "called_number": c_row.called_number_norm or c_row.called_number_raw,
                        "transaction_direction": direction,
                        "transaction_amount": fmt_decimal(amt),
                        "transaction_reference": b_row.utr_reference or b_row.upi_id,
                        "cdr_source": f"{c_row.source_filename}#row{c_row.source_row_number}",
                        "bank_source": f"{b_row.source_filename}#row{b_row.source_row_number}",
                        "date_only_precision": True,
                    }
                )

    warnings: list[str] = []
    if date_only_matches:
        warnings.append(
            f"{len(date_only_matches)} same-day bank/call match(es) lacked transaction clock "
            "time-of-day and are reported as date-only temporal overlaps."
        )

    all_matched_ids = list(dict.fromkeys(input_ids))
    if not matches and not date_only_matches:
        sample_refs = deduplicate_source_refs(
            [c.to_source_ref(case_number) for c in cdr_rows[:25]]
            + [b.to_source_ref(case_number) for b in bank_rows[:25]]
        )
        return (
            [
                AnalysisFinding(
                    result_key="cdr_bank_correlation_summary",
                    finding_category=FindingCategory.OBSERVED_FACT,
                    title=f"Zero Temporal Matches Within ±{window_minutes} Minute(s)",
                    description=(
                        f"Compared {len(timed_cdrs)} timestamped call(s) against {len(bank_rows)} "
                        "bank transaction(s); no temporal overlaps met the configured criteria."
                    ),
                    method_description=(
                        "UTC delta comparison between call_timestamp_utc and transaction time."
                    ),
                    parameters=params,
                    result_payload={
                        "exact_window_matches": [],
                        "date_only_matches": [],
                        "exact_match_count": 0,
                        "date_only_match_count": 0,
                    },
                    limitations="No matching timestamps observed within configured window.",
                    source_references=sample_refs,
                    input_record_ids=[
                        *(c.id for c in cdr_rows[:100]),
                        *(b.id for b in bank_rows[:100]),
                    ],
                )
            ],
            warnings,
        )

    return (
        [
            AnalysisFinding(
                result_key="cdr_bank_correlation_summary",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=(
                    f"Temporal Call/Transaction Overlaps: {len(matches)} Exact Window, "
                    f"{len(date_only_matches)} Date-Only"
                ),
                description=(
                    f"Identified {len(matches)} call(s) within ±{window_minutes} minute(s) of a "
                    f"timestamped transaction and {len(date_only_matches)} same-day match(es) "
                    "where bank clock time was absent."
                ),
                method_description=(
                    "Strict timestamp comparison (|call_ts - txn_ts| <= window_minutes * 60) with "
                    "explicit fallback separation for date-only bank rows."
                ),
                parameters=params,
                result_payload={
                    "exact_window_matches": matches[:100],
                    "date_only_matches": date_only_matches[:100],
                    "exact_match_count": len(matches),
                    "date_only_match_count": len(date_only_matches),
                },
                limitations=(
                    "A temporal proximity match is ONLY a chronological coincidence and does NOT "
                    "prove a call caused, authorized, or discussed any financial transaction."
                ),
                data_quality_note=warnings[0] if warnings else None,
                source_references=deduplicate_source_refs(refs),
                input_record_ids=all_matched_ids[:1000],
            )
        ],
        warnings,
    )


def correlate_ipdr_with_case(
    ipdr_rows: list[IpdrRow],
    cdr_rows: list[CdrRow],
    caf_rows: list[CafRow],
    bank_rows: list[BankRow],
    *,
    case_number: str | None = None,
    window_minutes: int = 60,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Defensible correlation between IPDR sessions, accounts, CAF identifiers, and CDR windows."""
    params = {"window_minutes": window_minutes}
    if not ipdr_rows:
        return (
            [
                AnalysisFinding(
                    result_key="ipdr_case_correlation",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No IPDR records available for cross-record correlation",
                    description="Zero parsed IPDR records present in active case.",
                    method_description="Account-reference and timestamp overlap matching.",
                    parameters=params,
                    result_payload={"account_matches": [], "temporal_overlaps": []},
                    limitations="IPDR dataset required.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    bank_by_acct: dict[str, list[BankRow]] = defaultdict(list)
    for b in bank_rows:
        if b.account_reference and b.account_reference.strip():
            bank_by_acct[b.account_reference.strip().lower()].append(b)

    caf_by_phone: dict[str, list[CafRow]] = defaultdict(list)
    for c in caf_rows:
        p = c.mobile_number_norm or c.mobile_number_raw
        if p:
            caf_by_phone[p.strip().lower()].append(c)

    account_matches: list[dict[str, Any]] = []
    temporal_overlaps: list[dict[str, Any]] = []
    shared_public_ips: dict[str, set[str]] = defaultdict(set)
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []
    window_sec = window_minutes * 60

    timed_cdrs = [(as_utc(c.call_timestamp_utc), c) for c in cdr_rows if c.call_timestamp_utc]

    for ip_row in ipdr_rows:
        input_ids.append(ip_row.id)
        if len(refs) < 250:
            refs.append(ip_row.to_source_ref(case_number))

        pub_ip = ip_row.public_ip_norm or (
            ip_row.source_ip_norm if ip_row.source_ip_scope == "PUBLIC" else None
        )
        if pub_ip and ip_row.account_reference:
            shared_public_ips[pub_ip].add(ip_row.account_reference.strip())

        acct = ip_row.account_reference.strip().lower() if ip_row.account_reference else None
        if acct:
            if acct in bank_by_acct:
                b_match = bank_by_acct[acct][0]
                input_ids.append(b_match.id)
                if len(refs) < 250:
                    refs.append(b_match.to_source_ref(case_number))
                account_matches.append(
                    {
                        "match_basis": "IPDR_ACCOUNT_TO_BANK_ACCOUNT",
                        "matched_value": ip_row.account_reference,
                        "ipdr_source_ip": ip_row.source_ip_norm or ip_row.source_ip_raw,
                        "bank_counterparty": b_match.counterparty_name,
                        "is_ambiguous": False,
                    }
                )
            norm_acct_phone = normalize_phone_identifier(acct)
            if norm_acct_phone and norm_acct_phone.lower() in caf_by_phone:
                c_match = caf_by_phone[norm_acct_phone.lower()][0]
                input_ids.append(c_match.id)
                if len(refs) < 250:
                    refs.append(c_match.to_source_ref(case_number))
                account_matches.append(
                    {
                        "match_basis": "IPDR_ACCOUNT_TO_CAF_MOBILE",
                        "matched_value": norm_acct_phone,
                        "subscriber_name": c_match.subscriber_name,
                        "is_ambiguous": False,
                    }
                )

        ip_start = as_utc(ip_row.session_start_utc)
        if ip_start:
            for cdr_ts, cdr_row in timed_cdrs:
                assert cdr_ts is not None
                if abs(int((cdr_ts - ip_start).total_seconds())) <= window_sec:
                    input_ids.append(cdr_row.id)
                    if len(refs) < 250:
                        refs.append(cdr_row.to_source_ref(case_number))
                    temporal_overlaps.append(
                        {
                            "ipdr_session_start_utc": ip_start.isoformat(),
                            "cdr_call_timestamp_utc": cdr_ts.isoformat(),
                            "source_ip": ip_row.source_ip_norm or ip_row.source_ip_raw,
                            "source_ip_scope": ip_row.source_ip_scope,
                            "calling_number": cdr_row.calling_number_norm
                            or cdr_row.calling_number_raw,
                            "account_reference": ip_row.account_reference,
                            "ambiguity_note": (
                                "Temporal overlap with shared/NAT IP does not establish "
                                "same subscriber identity."
                            ),
                        }
                    )
                    if len(temporal_overlaps) >= 100:
                        break

    cgnat_shared = [
        {"public_ip": ip, "account_references": sorted(accts)}
        for ip, accts in sorted(shared_public_ips.items())
        if len(accts) > 1
    ]

    return (
        [
            AnalysisFinding(
                result_key="ipdr_case_correlation",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=(
                    f"IPDR Cross-Record Comparison: {len(account_matches)} Reference Match(es), "
                    f"{len(temporal_overlaps)} Session/Call Overlap(s)"
                ),
                description=(
                    f"Matched {len(account_matches)} IPDR account references against Bank/CAF "
                    f"and {len(temporal_overlaps)} IPDR sessions within ±{window_minutes}m of CDRs."
                ),
                method_description=(
                    "Exact case-scoped normalized identifier match on account_reference plus "
                    "configurable UTC timestamp overlap window."
                ),
                parameters=params,
                result_payload={
                    "account_matches": account_matches[:50],
                    "temporal_overlaps": temporal_overlaps[:50],
                    "shared_public_ips_across_accounts": cgnat_shared[:25],
                },
                limitations=(
                    "IP addresses are never equated with individuals. Shared CGNAT IPs, dynamic "
                    "leases, and clock drift introduce substantial attribution ambiguity."
                ),
                source_references=deduplicate_source_refs(refs),
                input_record_ids=list(dict.fromkeys(input_ids))[:1500],
            )
        ],
        [],
    )


def correlate_cross_case_authorized(
    authorized_cases: dict[str, CaseModel],
    cross_data: dict[str, list[dict[str, Any]]],
    *,
    anchor_case_id: str,
    target_identifier: str | None = None,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Discover common normalized identifiers across ONLY caller-authorized cases.

    Never reveals unauthorized cases, never merges cases automatically, and flags
    ambiguous identifier types (names, public IPs) explicitly.
    """
    params = {
        "anchor_case_id": anchor_case_id,
        "authorized_case_count": len(authorized_cases),
        "target_identifier": target_identifier,
    }
    if len(authorized_cases) < 2:
        return (
            [
                AnalysisFinding(
                    result_key="cross_case_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="Cross-Case Correlation Requires At Least Two Authorized Cases",
                    description=(
                        f"Requesting IO currently has active access to {len(authorized_cases)} "
                        "case(s); cross-case discovery requires two or more authorized cases."
                    ),
                    method_description="Authorized-only CaseAssignmentModel scoped index.",
                    parameters=params,
                    result_payload={"matches": [], "authorized_case_ids": sorted(authorized_cases)},
                    limitations="Unauthorized cases are strictly excluded and never disclosed.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    # Map (id_type, normalized_value) -> {case_id -> list[(raw, source_ref)]}
    index: dict[tuple[str, str], dict[str, list[tuple[str, AnalysisSourceRef]]]] = defaultdict(
        lambda: defaultdict(list)
    )

    def _add(
        id_type: str,
        norm_val: str | None,
        raw_val: str | None,
        row: dict[str, Any],
        rec_type: str,
        ts_val: Any = None,
    ) -> None:
        if not norm_val or not norm_val.strip():
            return
        cid = str(row["case_id"])
        if cid not in authorized_cases:
            return
        norm_clean = norm_val.strip().lower()
        if target_identifier and target_identifier.strip().lower() not in norm_clean:
            norm_phone_filter = normalize_phone_identifier(target_identifier)
            if not norm_phone_filter or norm_phone_filter.lower() != norm_clean:
                return
        ts_iso = None
        if isinstance(ts_val, datetime):
            dt = as_utc(ts_val)
            ts_iso = dt.isoformat() if dt else None
        elif ts_val is not None:
            ts_iso = str(ts_val)

        ref = build_source_ref(
            record_id=str(row["id"]),
            record_type=rec_type,
            case_id=cid,
            case_number=authorized_cases[cid].crime_number,
            evidence_file_id=row.get("evidence_file_id"),
            source_filename=row.get("source_filename"),
            source_relative_path=row.get("source_relative_path"),
            row_number=row.get("source_row_number"),
            page_number=row.get("source_page_number"),
            source_sha256=row.get("source_sha256"),
            processing_job_id=row.get("job_id"),
            timestamp_iso=ts_iso,
        )
        index[(id_type, norm_clean)][cid].append((raw_val or norm_val, ref))

    for r in cross_data.get("CDR", []):
        _add(
            "PHONE",
            r.get("calling_number_norm") or normalize_phone_identifier(r.get("calling_number_raw")),
            r.get("calling_number_raw"),
            r,
            "CDR",
            r.get("call_timestamp_utc"),
        )
        _add(
            "PHONE",
            r.get("called_number_norm") or normalize_phone_identifier(r.get("called_number_raw")),
            r.get("called_number_raw"),
            r,
            "CDR",
            r.get("call_timestamp_utc"),
        )
        _add("IMEI", r.get("imei"), r.get("imei"), r, "CDR", r.get("call_timestamp_utc"))
        _add("IMSI", r.get("imsi"), r.get("imsi"), r, "CDR", r.get("call_timestamp_utc"))

    for r in cross_data.get("IPDR", []):
        for field in ("source_ip_norm", "destination_ip_norm", "public_ip_norm"):
            _add("IP_ADDRESS", r.get(field), r.get(field), r, "IPDR", r.get("session_start_utc"))
        _add(
            "BANK_ACCOUNT",
            r.get("account_reference"),
            r.get("account_reference"),
            r,
            "IPDR",
            r.get("session_start_utc"),
        )

    for r in cross_data.get("CAF", []):
        _add(
            "PHONE",
            r.get("mobile_number_norm") or normalize_phone_identifier(r.get("mobile_number_raw")),
            r.get("mobile_number_raw"),
            r,
            "CAF",
        )
        _add("IMEI", r.get("imei_at_activation"), r.get("imei_at_activation"), r, "CAF")
        _add("NAME", r.get("subscriber_name"), r.get("subscriber_name"), r, "CAF")

    for r in cross_data.get("BANK", []):
        _add(
            "BANK_ACCOUNT",
            r.get("account_reference"),
            r.get("account_reference"),
            r,
            "BANK",
            r.get("txn_date_norm"),
        )
        _add("UPI_ID", r.get("upi_id"), r.get("upi_id"), r, "BANK", r.get("txn_date_norm"))
        _add("NAME", r.get("counterparty_name"), r.get("counterparty_name"), r, "BANK")

    matches: list[dict[str, Any]] = []
    all_refs: list[AnalysisSourceRef] = []
    all_ids: list[str] = []

    for (id_type, norm_val), case_map in sorted(index.items()):
        if len(case_map) < 2:
            continue
        is_ambiguous = id_type in {"NAME", "IP_ADDRESS"}
        case_occurrences: list[dict[str, Any]] = []
        for cid, items in sorted(case_map.items()):
            case_obj = authorized_cases[cid]
            raw_samples = sorted({raw for raw, _ in items})[:5]
            case_occurrences.append(
                {
                    "case_id": cid,
                    "crime_number": case_obj.crime_number,
                    "record_count": len(items),
                    "raw_values": raw_samples,
                }
            )
            for _, ref in items[:10]:
                all_refs.append(ref)
                all_ids.append(ref.record_id)

        matches.append(
            {
                "identifier_type": id_type,
                "normalized_value": norm_val,
                "matched_case_count": len(case_map),
                "is_ambiguous": is_ambiguous,
                "ambiguity_note": (
                    "Common names or shared/CGNAT IP addresses frequently collide without "
                    "indicating a shared physical actor."
                    if is_ambiguous
                    else None
                ),
                "authorized_cases": case_occurrences,
            }
        )

    matches.sort(
        key=lambda m: (
            -m["matched_case_count"],
            m["identifier_type"],
            m["normalized_value"],
        )
    )

    if not matches:
        sample_refs: list[AnalysisSourceRef] = []
        return (
            [
                AnalysisFinding(
                    result_key="cross_case_summary",
                    finding_category=FindingCategory.OBSERVED_FACT,
                    title="No Common Identifiers Found Across Authorized Cases",
                    description=(
                        f"Searched {len(authorized_cases)} authorized case(s); zero identifiers "
                        "matched across two or more authorized cases."
                    ),
                    method_description=(
                        "Case-authorization-scoped identifier normalization & grouping."
                    ),
                    parameters=params,
                    result_payload={
                        "matches": [],
                        "authorized_cases_searched": len(authorized_cases),
                    },
                    limitations="Unauthorized cases were excluded before querying.",
                    source_references=sample_refs,
                    input_record_ids=[],
                )
            ],
            [],
        )

    return (
        [
            AnalysisFinding(
                result_key="cross_case_summary",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=f"Common Identifiers Across Authorized Cases ({len(matches)} match(es))",
                description=(
                    f"Discovered {len(matches)} normalized identifier(s) shared across 2 or more "
                    f"of your {len(authorized_cases)} authorized cases."
                ),
                method_description=(
                    "Per-case CaseAssignmentModel pre-filter -> identifier normalization -> "
                    "exact multi-case grouping preserving raw values & source references."
                ),
                parameters=params,
                result_payload={
                    "matches": matches[:100],
                    "total_common_identifiers": len(matches),
                    "authorized_cases_searched": len(authorized_cases),
                },
                limitations=(
                    "Matches span only authorized cases; ambiguous types (names, public IPs) may "
                    "reflect homonyms or CGNAT sharing; cases remain isolated."
                ),
                source_references=deduplicate_source_refs(all_refs, max_refs=250),
                input_record_ids=list(dict.fromkeys(all_ids))[:1500],
            )
        ],
        [],
    )
