# Synthetic Demonstration Dataset (`SYNTHETIC TEST DATA ONLY`)

All files in this folder contain **strictly synthetic, fictitious investigation test records** created for CyberInvest AI Phase 1 MVP validation and demonstrations. None of the phone numbers (`9000000001`–`9000000004`), IP addresses (`192.0.2.x`, `198.51.100.x`, `10.240.x.x`), subscriber names, bank accounts (`SYNTH-ACCT-001`), or UTRs represent real persons or incidents.

## Files Included

1. `cdr_synthetic.csv` — Sample Call Detail Records showing repeated calls between `9000000001` and `9000000002`, a late-night incoming call, and an IMEI change (`350000000000001` -> `350000000000099`) for deterministic IMEI/IMSI analysis.
2. `bank_synthetic.csv` — Sample Bank Statement showing credits (`50000.00`, `20000.00`) followed rapidly by debits (`49500.00`, `10000.00`) within minutes of calls in `cdr_synthetic.csv`, plus round-value amounts (`Decimal`-safe).
3. `caf_synthetic.csv` — Sample Customer Application Form data covering `9000000001` and `9000000002` (deliberately omitting `9000000003` and `9000000004` so Guidance gap detection highlights missing CAF coverage).
4. `ipdr_synthetic.csv` — Sample IP Detail Records using RFC 5737 TEST-NET / RFC 1918 addresses and shared CGNAT public IP (`198.51.100.24`).

> **Integrity Reminder:** When assigning `demo/synthetic_dataset/` to a test case in CyberInvest AI, files are hashed (`SHA-256`) in-place and opened strictly read-only. Never place generated reports inside the evidence folder.
