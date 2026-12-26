# Deterministic CDR Analysis Modules

## Scope

All CDR modules operate deterministically on `parsed_cdr_records` scoped to one authorized case (`backend/app/analysis/algorithms/cdr_profile.py`), rejecting `REJECTED` ingest rows and reporting missing fields explicitly.

## 1. Contact Frequency (`CONTACT_FREQUENCY` — `analyze_contact_frequency`)

- Groups all matching calls by counterparty (or `calling -> called` pair if no `target_number` is set).
- Tracks `incoming_calls`, `outgoing_calls`, `total_calls`, `total_duration_seconds`, `active_days_count`, and first/last UTC timestamps.
- Ranks by `call_count` or `duration_seconds` while preserving exact `repeated_contacts_count` and `single_occurrence_contacts_count` so infrequent contacts are never discarded.

## 2. Time-Based Activity (`TIME_ACTIVITY` — `analyze_time_activity`)

- Aggregates UTC hourly (`00..23`) and daily call counts, plus daily first and last call timestamps.
- **Night Window (`night_start_hour`..`night_end_hour`, default `22`–`05` UTC):** Emitted strictly as `POTENTIAL_INDICATOR` with an explicit limitation stating shift work, timezones, and personal schedules explain night calls without indicating unlawful intent.
- **Volume Spikes (`spike_multiplier`, default `2.0x` daily mean & min 5 calls)** and **Inactivity Gaps (`gap_hours_threshold`, default `24h`)**: Recorded neutrally; gaps may reflect missing CDR imports or powered-off devices.

## 3. IMEI & IMSI Analysis (`IMEI_IMSI` — `analyze_imei_imsi`)

- Maps `phone -> IMEI`, `phone -> IMSI`, chronological IMEI transitions per phone, and multi-number IMEIs/IMSIs (`POTENTIAL_INDICATOR`).
- Compares CAF `imei_at_activation` against CDR-observed IMEIs (`DATA_INCONSISTENCY` when absent).
- Explicitly warns that shared IMEIs/IMSIs can reflect dual-SIM phones, second-hand device resale, or carrier reporting quirks rather than theft or cloning.

## 4. Cell Tower Analysis (`CELL_TOWERS` — `analyze_cell_towers`)

- Computes `cell_id` frequencies, `tower_location` frequencies, and chronological `cell_id` transitions.
- Reports `records_missing_cell_id` and `records_missing_tower_location` counts explicitly.
- Never fabricates latitude/longitude coordinates and warns that tower sector attachment is approximate radio coverage rather than exact physical location.
