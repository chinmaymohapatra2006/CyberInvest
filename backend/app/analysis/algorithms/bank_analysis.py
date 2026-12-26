"""Deterministic bank financial analysis strictly using Decimal arithmetic."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from app.analysis.contracts import AnalysisFinding, AnalysisSourceRef, FindingCategory
from app.analysis.data_access import BankRow
from app.analysis.provenance import deduplicate_source_refs
from app.analysis.validation import fmt_decimal

_ZERO = Decimal("0.00")


def _max_amount(row: BankRow) -> Decimal:
    return max(row.debit_amount or _ZERO, row.credit_amount or _ZERO)


def analyze_bank_transactions(
    bank_rows: list[BankRow],
    *,
    case_number: str | None = None,
    account_reference: str | None = None,
    rapid_window_days: int = 1,
    round_amount_multiple: Decimal = Decimal("1000.00"),
    burst_min_count: int = 3,
    volume_spike_multiplier: Decimal = Decimal("3.0"),
    date_from: date | None = None,
    date_to: date | None = None,
    top_n: int = 20,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Analyze parsed bank transactions strictly with decimal.Decimal (never float)."""
    params = {
        "account_reference": account_reference,
        "rapid_window_days": rapid_window_days,
        "round_amount_multiple": fmt_decimal(round_amount_multiple),
        "burst_min_count": burst_min_count,
        "volume_spike_multiplier": str(volume_spike_multiplier),
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "top_n": top_n,
    }
    if not bank_rows:
        return (
            [
                AnalysisFinding(
                    result_key="bank_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No parsed bank transactions available",
                    description=(
                        "Zero parsed bank transactions matched the authorized case and filters."
                    ),
                    method_description="Decimal-safe summation over parsed bank transactions.",
                    parameters=params,
                    result_payload={
                        "transaction_count": 0,
                        "total_credits": "0.00",
                        "total_debits": "0.00",
                        "net_flow": "0.00",
                    },
                    limitations="No bank records available for analysis.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    total_credits = _ZERO
    total_debits = _ZERO
    daily_totals: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"credits": _ZERO, "debits": _ZERO, "count": 0}
    )
    counterparty_stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "total_debit": _ZERO, "total_credit": _ZERO}
    )
    upi_stats: Counter[str] = Counter()
    balance_points: list[dict[str, Any]] = []
    missing_balance = 0
    ambiguous_rows: list[dict[str, Any]] = []
    nonzero_amounts: list[Decimal] = []
    round_txns: list[dict[str, Any]] = []
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    for row in bank_rows:
        input_ids.append(row.id)
        if len(refs) < 250:
            refs.append(row.to_source_ref(case_number))

        cr = row.credit_amount or _ZERO
        dr = row.debit_amount or _ZERO
        total_credits += cr
        total_debits += dr

        amt = _max_amount(row)
        if amt > _ZERO:
            nonzero_amounts.append(amt)
            if round_amount_multiple > _ZERO and (amt % round_amount_multiple) == _ZERO:
                round_txns.append(
                    {
                        "record_id": row.id,
                        "date": row.txn_date_norm.isoformat() if row.txn_date_norm else None,
                        "amount": fmt_decimal(amt),
                        "direction": "CREDIT" if cr >= dr else "DEBIT",
                        "utr_reference": row.utr_reference,
                        "source_row": row.source_row_number,
                    }
                )

        if row.txn_date_norm:
            d_key = row.txn_date_norm.isoformat()
            daily_totals[d_key]["credits"] += cr
            daily_totals[d_key]["debits"] += dr
            daily_totals[d_key]["count"] += 1

        if row.counterparty_name and row.counterparty_name.strip():
            cp = row.counterparty_name.strip()
            counterparty_stats[cp]["count"] += 1
            counterparty_stats[cp]["total_debit"] += dr
            counterparty_stats[cp]["total_credit"] += cr

        if row.upi_id and row.upi_id.strip():
            upi_stats[row.upi_id.strip().lower()] += 1

        if row.balance_amount is not None:
            balance_points.append(
                {
                    "date": row.txn_date_norm.isoformat() if row.txn_date_norm else None,
                    "balance": fmt_decimal(row.balance_amount),
                    "source_row": row.source_row_number,
                }
            )
        else:
            missing_balance += 1

        if row.dr_cr_ambiguous:
            ambiguous_rows.append(
                {
                    "record_id": row.id,
                    "date": row.txn_date_norm.isoformat() if row.txn_date_norm else None,
                    "narration": row.narration[:120] if row.narration else None,
                    "source_row": row.source_row_number,
                }
            )

    largest_txns = sorted(
        bank_rows,
        key=lambda r: (-_max_amount(r), r.id),
    )[:top_n]
    largest_payload = [
        {
            "record_id": r.id,
            "date": r.txn_date_norm.isoformat() if r.txn_date_norm else None,
            "credit_amount": fmt_decimal(r.credit_amount),
            "debit_amount": fmt_decimal(r.debit_amount),
            "counterparty_name": r.counterparty_name,
            "upi_id": r.upi_id,
            "utr_reference": r.utr_reference,
            "source_filename": r.source_filename,
            "source_row": r.source_row_number,
        }
        for r in largest_txns
    ]

    repeated_counterparties = [
        {
            "counterparty_name": name,
            "transaction_count": st["count"],
            "total_credit": fmt_decimal(st["total_credit"]),
            "total_debit": fmt_decimal(st["total_debit"]),
        }
        for name, st in sorted(
            counterparty_stats.items(), key=lambda x: (-x[1]["count"], x[0])
        )[:top_n]
    ]

    daily_series = [
        {
            "date": d,
            "transaction_count": v["count"],
            "total_credits": fmt_decimal(v["credits"]),
            "total_debits": fmt_decimal(v["debits"]),
        }
        for d, v in sorted(daily_totals.items())
    ]

    # Rapid credit followed by debit within configurable day window.
    dated_rows = sorted(
        [r for r in bank_rows if r.txn_date_norm is not None],
        key=lambda r: (r.txn_date_norm, r.source_row_number or 0, r.id),  # type: ignore[arg-type]
    )
    rapid_pairs: list[dict[str, Any]] = []
    for i, cr_row in enumerate(dated_rows):
        if not cr_row.credit_amount or cr_row.credit_amount <= _ZERO:
            continue
        cr_amt = cr_row.credit_amount
        assert cr_row.txn_date_norm is not None
        for dr_row in dated_rows[i + 1 :]:
            assert dr_row.txn_date_norm is not None
            day_diff = (dr_row.txn_date_norm - cr_row.txn_date_norm).days
            if day_diff > rapid_window_days:
                break
            if dr_row.debit_amount and dr_row.debit_amount >= (cr_amt * Decimal("0.75")):
                rapid_pairs.append(
                    {
                        "credit_date": cr_row.txn_date_norm.isoformat(),
                        "credit_amount": fmt_decimal(cr_amt),
                        "credit_row": cr_row.source_row_number,
                        "debit_date": dr_row.txn_date_norm.isoformat(),
                        "debit_amount": fmt_decimal(dr_row.debit_amount),
                        "debit_row": dr_row.source_row_number,
                        "days_apart": day_diff,
                    }
                )
                break

    burst_days = [
        {
            "date": d,
            "transaction_count": v["count"],
            "total_credits": fmt_decimal(v["credits"]),
            "total_debits": fmt_decimal(v["debits"]),
        }
        for d, v in sorted(daily_totals.items())
        if v["count"] >= burst_min_count
    ]

    volume_spikes: list[dict[str, Any]] = []
    mean_amt = _ZERO
    if nonzero_amounts:
        mean_amt = (sum(nonzero_amounts, _ZERO) / Decimal(len(nonzero_amounts))).quantize(
            Decimal("0.01")
        )
        threshold = (mean_amt * volume_spike_multiplier).quantize(Decimal("0.01"))
        for r in bank_rows:
            amt = _max_amount(r)
            if amt >= threshold and amt > _ZERO:
                volume_spikes.append(
                    {
                        "record_id": r.id,
                        "date": r.txn_date_norm.isoformat() if r.txn_date_norm else None,
                        "amount": fmt_decimal(amt),
                        "mean_transaction_amount": fmt_decimal(mean_amt),
                        "utr_reference": r.utr_reference,
                        "source_row": r.source_row_number,
                    }
                )

    deduped = deduplicate_source_refs(refs)
    warnings: list[str] = []
    if ambiguous_rows:
        warnings.append(f"{len(ambiguous_rows)} bank row(s) flagged DR/CR ambiguous at ingest.")

    findings = [
        AnalysisFinding(
            result_key="bank_summary",
            finding_category=FindingCategory.CALCULATED_STATISTIC,
            title=f"Bank Statement Totals ({len(bank_rows)} transaction(s))",
            description=(
                f"Credits total {fmt_decimal(total_credits)}, Debits total "
                f"{fmt_decimal(total_debits)} across {len(bank_rows)} parsed row(s)."
            ),
            method_description=(
                "Exact decimal.Decimal fixed-precision aggregation (zero float arithmetic) "
                "over accepted/flagged parsed bank transactions."
            ),
            parameters=params,
            result_payload={
                "transaction_count": len(bank_rows),
                "total_credits": fmt_decimal(total_credits),
                "total_debits": fmt_decimal(total_debits),
                "net_flow": fmt_decimal(total_credits - total_debits),
                "mean_nonzero_amount": fmt_decimal(mean_amt),
                "daily_totals": daily_series,
                "largest_transactions": largest_payload,
                "repeated_counterparties": repeated_counterparties,
                "repeated_upi_ids": [
                    {"upi_id": u, "count": c} for u, c in upi_stats.most_common(top_n)
                ],
                "balance_trend": balance_points[:100],
                "missing_balance_count": missing_balance,
            },
            limitations=(
                "Parsed balances and counterparty fields depend on bank statement export layout; "
                "transactions without explicit time-of-day are ordered by statement row."
            ),
            data_quality_note=warnings[0] if warnings else None,
            source_references=deduped,
            input_record_ids=input_ids[:2000],
        )
    ]

    if rapid_pairs or round_txns or burst_days or volume_spikes:
        findings.append(
            AnalysisFinding(
                result_key="bank_potential_indicators",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=(
                    f"Transaction Indicators: {len(rapid_pairs)} Rapid Turnaround(s), "
                    f"{len(round_txns)} Round-Value, {len(burst_days)} Burst Day(s), "
                    f"{len(volume_spikes)} Volume Spike(s)"
                ),
                description=(
                    "Neutral threshold-based financial indicators calculated from configured "
                    "window, multiple, count, and mean-multiplier parameters."
                ),
                method_description=(
                    "Deterministic Decimal comparisons for rapid credit-to-debit >=75%, "
                    "exact modulo round amounts, daily burst count, and mean-multiple spikes."
                ),
                parameters=params,
                result_payload={
                    "rapid_credit_debit_pairs": rapid_pairs[:50],
                    "round_value_transactions": round_txns[:50],
                    "burst_activity_days": burst_days[:50],
                    "volume_spike_transactions": volume_spikes[:50],
                },
                limitations=(
                    "Indicators reflect statistical thresholds only and do NOT classify any "
                    "transaction as fraud, laundering, or unlawful conduct."
                ),
                source_references=deduped,
                input_record_ids=input_ids[:500],
            )
        )

    if ambiguous_rows:
        findings.append(
            AnalysisFinding(
                result_key="bank_ambiguous_drcr",
                finding_category=FindingCategory.DATA_INCONSISTENCY,
                title=f"Ambiguous Debit/Credit Rows ({len(ambiguous_rows)})",
                description="Bank statement rows marked dr_cr_ambiguous require IO verification.",
                method_description="Parser dr_cr_ambiguous flag inspection.",
                parameters=params,
                result_payload={"ambiguous_rows": ambiguous_rows[:50]},
                limitations="Ambiguous rows should be verified against original PDF/CSV statement.",
                source_references=deduped,
                input_record_ids=[r["record_id"] for r in ambiguous_rows[:500]],
            )
        )

    return findings, warnings
