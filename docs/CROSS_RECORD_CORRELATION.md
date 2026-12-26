# Cross-Record Temporal & Identifier Correlation

Implemented in `backend/app/analysis/algorithms/correlation.py` strictly inside a single authorized case boundary.

## 1. CDR ↔ Bank Temporal Correlation (`CDR_BANK_CORRELATION`)

- Compares `call_timestamp_utc` from `parsed_cdr_records` against parsed bank transaction timestamps (`txn_date_norm` + optional `txn_time_raw`) within a configurable `window_minutes` (default `30`, allowed `1..1440`).
- **Precision Separation:**
  - When a bank row provides valid clock time (`HH:MM` or `HH:MM:SS`), records are matched iff `|call_ts - txn_ts| <= window_minutes * 60` (`exact_window_matches`, reporting exact signed `time_difference_seconds`).
  - When a bank row carries only a date (`txn_time_raw` null/unparseable), matches are separated explicitly into `date_only_matches` with `date_only_precision: true` and an explicit warning; clock time is **never** invented.
- **Limitation:** Temporal coincidence never establishes that a call caused, discussed, or authorized a bank transaction.

## 2. IPDR ↔ Case Records Correlation (`IPDR_CASE_CORRELATION`)

- **Deterministic Reference Joins:** Exact case-scoped matches between `ipdr.account_reference` and `bank.account_reference`, or normalized phone lookup against `caf.mobile_number_norm`.
- **Temporal Session Overlaps:** Identifies IPDR `session_start_utc` events within ±`window_minutes` of `cdr.call_timestamp_utc`, labeling every overlap with an ambiguity notice noting dynamic leasing / CGNAT.
- **Shared Public IP Detection:** Flags public IP addresses shared across multiple `account_reference` values (`shared_public_ips_across_accounts`) to prevent false subscriber conflation.
