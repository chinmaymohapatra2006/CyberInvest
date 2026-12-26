# Data Normalization Specification (`normalization.py`)

Normalization executes separately from format reading and records raw values alongside normalized values.

| Domain | Function | Behavior & Guarantees |
| --- | --- | --- |
| Phone Numbers | `normalize_phone(raw)` | Strips whitespace, hyphens, and parentheses; validates `^\+?\d{7,15}$`; preserves raw input; never invents missing country codes. Non-matching strings set `valid=False` with a warning. |
| Dates & Timestamps | `normalize_date_only(raw)`, `normalize_datetime(...)` | Parses ISO-8601 (`datetime.fromisoformat`, converting explicit offsets to UTC) and unambiguous formats (`YYYY-MM-DD`, `DD-Mon-YYYY`). Numeric `AA/BB/YYYY` dates with both `AA <= 12` and `BB <= 12` (and `AA != BB`) are flagged `ambiguous=True` with `normalized_utc=None` rather than guessing `DD/MM` vs `MM/DD`. |
| IP Addresses | `normalize_ip(raw)` | Uses Python standard-library `ipaddress.ip_address(...)`; handles both IPv4 and IPv6; classifies scope accurately as `PUBLIC`, `PRIVATE`, or `RESERVED`. |
| Currency / Amounts | `normalize_decimal_amount(raw)` | Strips commas, currency symbols (`$`, `₹`, `INR`, `USD`, etc.), detects trailing `DR`/`CR` hints and accounting parentheses `(amount)`, and quantizes with `decimal.Decimal("0.01")` (zero floating-point math). |
| Identifiers | `clean_identifier(raw)` | Trims outer whitespace while returning exact string digits so leading zeros in IMEI, IMSI, ICCID, SIM numbers, Cell IDs, and account references are preserved without numeric truncation. |
