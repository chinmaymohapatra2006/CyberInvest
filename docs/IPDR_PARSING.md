# IPDR Parsing Specification (`ipdr.py`)

## Supported Source Formats
- `CSV` (`csv_ipdr_parser` v1.0.0)
- `XLSX` (`xlsx_ipdr_parser` v1.0.0)
- `XLS` (`xls_ipdr_parser` v1.0.0)

## Extracted & Normalized Fields (`parsed_ipdr_records`)
- `source_ip_raw`, `source_ip_norm`, `source_ip_scope` (`PUBLIC` | `PRIVATE` | `RESERVED`)
- `destination_ip_raw`, `destination_ip_norm`, `destination_ip_scope`
- `source_port`, `destination_port`
- `protocol`
- `session_start_raw` / `session_start_utc`
- `session_end_raw` / `session_end_utc`
- `data_volume_bytes`
- `public_ip_raw`, `public_ip_norm`, `private_ip_raw`, `private_ip_norm`
- `nat_info`, `account_reference`
- `extra_fields`: Unmapped provider-specific columns.

## Validation Rules (`validate_ipdr_fields`)
1. `IPDR_IP_REQUIRED` (`REJECTED`): Both `source_ip` and `public_ip` are missing.
2. `IPDR_IP_VALID` (`REJECTED`): Any provided IP string fails standard-library `ipaddress.ip_address(...)` parsing.
3. `IPDR_PORT_RANGE` (`REJECTED`): Source or destination port is outside `0..65535` or non-integer.
4. `IPDR_SESSION_ORDER` (`REJECTED`): `session_end_utc < session_start_utc`.
5. `IPDR_VOLUME_NON_NEGATIVE` (`REJECTED`): Negative data byte count.
6. Non-public IP scope is recorded accurately without assuming every IP is internet-routable, and subscriber identity is never guessed from IP addresses alone.
