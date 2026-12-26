# Deterministic IPDR Session & NAT Analysis (`IPDR_ANALYSIS`)

## Purpose

Analyzes case-scoped `parsed_ipdr_records` deterministically (`backend/app/analysis/algorithms/ipdr_analysis.py`).

## Calculations & Classification

- **Live RFC Validation:** Uses Python's standard `ipaddress.ip_address()` to validate and classify each IP into `PUBLIC`, `PRIVATE`, `RESERVED`, or `INVALID`.
- **Malformed IPs:** Rejected from scope statistics and reported separately under `FindingCategory.DATA_INCONSISTENCY` (`ipdr_invalid_ips`).
- **Aggregations:**
  - `session_count`, `total_session_duration_seconds`, and integer `total_data_volume_bytes`.
  - Top source IPs, destination IPs, source ports, destination ports, and protocols.
  - Hourly (`00..23` UTC) and daily session distribution.
  - Explicit NAT pairing summary mapping `(private_ip_norm, public_ip_norm)` to session counts and `account_reference` values.

## Investigational Limitations

- **CGNAT & Dynamic Leases:** Public IPv4 addresses are routinely shared concurrently across many subscribers behind Carrier-Grade NAT or reassigned dynamically.
- **No Identity Attribution:** An IP address observed in IPDR data never identifies an individual without corroborating ISP DHCP/RADIUS lease logs and lawful subscriber records.
