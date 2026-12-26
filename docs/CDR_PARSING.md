# CDR Parsing Specification (`cdr.py`)

## Supported Source Formats
- `CSV` (`csv_cdr_parser` v1.0.0)
- `XLSX` (`xlsx_cdr_parser` v1.0.0)
- `XLS` (`xls_cdr_parser` v1.0.0)

## Extracted & Normalized Fields (`parsed_cdr_records`)
- `calling_number_raw` / `calling_number_norm`
- `called_number_raw` / `called_number_norm`
- `call_date_raw`, `call_time_raw`
- `call_timestamp_raw` / `call_timestamp_utc`
- `duration_seconds`
- `call_type`
- `imei`, `imsi`, `cell_id`, `tower_location`
- `extra_fields`: JSON map preserving all provider-specific unmapped columns without silently discarding data.

## Preamble & Column Aliases
`detect_headers_and_suggest_mapping` evaluates up to 25 leading rows to skip telecom export banners (e.g., `"Telco Export Banner"`) and matches known header aliases including `a_party`, `msisdn_a`, `b_party`, `msisdn_b`, `call_date`, `call_time`, `call_date_time`, `dur`, `first_cgi`, `bts_location`.

## Validation Rules (`validate_cdr_fields`)
1. `CDR_PARTIES_REQUIRED` (`REJECTED`): Both calling and called numbers are missing.
2. `CDR_TIMESTAMP_REQUIRED` (`REJECTED`): Combined timestamp and call date are missing.
3. `CDR_TIMESTAMP_INVALID` (`REJECTED`): Timestamp could not be parsed unambiguously.
4. `CDR_DURATION_NON_NEGATIVE` (`REJECTED`): Call duration is negative.
5. `CDR_WARNINGS` (`ACCEPTED_WITH_WARNINGS`): Phone number format or optional duration warning recorded while keeping raw values intact.
