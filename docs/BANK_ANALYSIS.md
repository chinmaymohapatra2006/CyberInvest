# Deterministic Bank Transaction Analysis (`BANK_ANALYSIS`)

## Purpose

Performs exact, decimal-safe financial summarization and neutral threshold indicator scanning over case-scoped `parsed_bank_transactions` (`backend/app/analysis/algorithms/bank_analysis.py`).

## Strict Financial Arithmetic Policy

- **Zero Floating-Point Money Math:** All amounts read from SQL `Numeric(18, 2)` columns use `decimal.Decimal` directly (`Decimal("0.00")`) and are formatted deterministically via `fmt_decimal()` to fixed two-decimal strings (`"10000.30"`), avoiding binary float rounding error (`0.1 + 0.2`).
- Rejected rows (`validation_outcome == 'REJECTED'`) are excluded from totals and surfaced as job warnings.

## Summary Metrics & Neutral Indicators

- **Totals:** `total_credits`, `total_debits`, `net_flow`, `mean_nonzero_amount`, `daily_totals`, top `top_n` `largest_transactions`, `repeated_counterparties`, `repeated_upi_ids`, chronological `balance_trend` points, and `missing_balance_count`.
- **Potential Indicators (`FindingCategory.POTENTIAL_INDICATOR`):**
  1. `rapid_credit_debit_pairs`: Credit followed within `rapid_window_days` (default `1`) by a debit >= 75% of the credit amount.
  2. `round_value_transactions`: Amounts evenly divisible (`%`) by `round_amount_multiple` (default `1000.00`).
  3. `burst_activity_days`: Days recording >= `burst_min_count` transactions (default `3`).
  4. `volume_spike_transactions`: Transactions >= `mean_nonzero_amount * volume_spike_multiplier` (default `3.0x`).
- **Ambiguity Handling:** Rows marked `dr_cr_ambiguous = True` at ingest are emitted separately as `FindingCategory.DATA_INCONSISTENCY` (`bank_ambiguous_drcr`) for IO verification.

## Limitations

- Deterministic threshold indicators identify arithmetic patterns only; they never classify transactions as fraud, money laundering, or criminal proceeds.
- Bank records lacking transaction time-of-day are ordered by statement row rather than intra-day chronology.
