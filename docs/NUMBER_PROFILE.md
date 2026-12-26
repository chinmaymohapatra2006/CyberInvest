# Phone Number Profile Analysis (`NUMBER_PROFILE`)

## Purpose

Generates a deterministic communication and registration profile for a target phone number inside a single authorized investigation case (`analyze_number_profile` in `backend/app/analysis/algorithms/cdr_profile.py`).

## Inputs & Data Sources

- `parsed_cdr_records` filtered to `case_id` and `validation_outcome != 'REJECTED'` where calling or called number matches the normalized phone target (`+`-prefixed E.164-like form or trailing 10 digits).
- `parsed_caf_records` matching `mobile_number_norm` or `mobile_number_raw` inside the same case.
- Optional inclusive UTC `date_from` and `date_to` filters plus `top_n` (`1..100`).

## Computed Outputs

- Total calls, incoming count, outgoing count, self/other direction count.
- Unique counterparties and top `top_n` contacts sorted deterministically by call count then duration.
- First and last recorded UTC communication timestamps (`first_activity_utc`, `last_activity_utc`).
- Total recorded call duration in seconds (`total_duration_seconds`).
- Hourly (`00..23` UTC) and daily call distributions.
- Matched CAF subscriber details (operator, circle, ICCID, SIM, activation IMEI, and `is_uncertain` flag).
- Distinct related IMEIs, IMSIs, Cell IDs, and tower descriptions.
- Emits a `POTENTIAL_INDICATOR` finding (`number_profile_multiple_identifiers`) when multiple distinct IMEIs or IMSIs appear for the number.

## Limitations

- CAF records identify the **registered subscriber** only and never prove who physically possessed or used the SIM/device during a specific call.
- Missing or negative duration rows are omitted from duration totals and flagged via `data_quality_note`.
- Absence of parsed CDR rows indicates zero imported records matching the filter, not proof that no communication occurred.
