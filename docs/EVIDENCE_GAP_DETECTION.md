# Deterministic Evidence-Gap Detection Rules

Implemented in `backend/app/guidance/gaps.py` (`EvidenceGapDetector`).

## Implemented Rules

- **`GAP-001` (`RULE-GAP-CDR-NO-CAF` v1.0.0, `HIGH`):** CDR records exist (`cdr_count > 0`) while zero CAF subscriber records are parsed (`caf_count == 0`).
- **`GAP-002` (`RULE-GAP-UNMATCHED-NUMBERS` v1.0.0, `MEDIUM`):** Active phone numbers observed in CDRs have no matching normalized CAF record inside the active case.
- **`GAP-003` (`RULE-GAP-IPDR-INCOMPLETE` v1.0.0, `MEDIUM`):** IPDR records exist with null `session_start_utc` timestamps or missing `nat_info`.
- **`GAP-004` (`RULE-GAP-BANK-INCOMPLETE` v1.0.0, `MEDIUM`):** Bank rows lack `utr_reference`, `account_reference`, or intra-day clock time (`txn_time_raw`).
- **`GAP-005` (`RULE-GAP-UNPROCESSED-FILES` v1.0.0, `HIGH`):** Inventoried CSV/XLSX/XLS/Text/PDF files lack completed parsing or local OCR execution.
- **`GAP-006` (`RULE-GAP-OCR-REVIEW` v1.0.0, `HIGH`):** OCR extracted pages have `is_low_confidence == True` or `review_status IN ('PENDING_REVIEW', 'UNREVIEWED')`.
- **`GAP-007` (`RULE-GAP-PARSE-ERRORS` v1.0.0, `HIGH`):** Case contains `RejectedRecordModel` validation rejections or unconfirmed/ambiguous `ColumnMappingModel` configurations.
- **`GAP-008` (`RULE-GAP-INTEGRITY` v1.0.0, `CRITICAL`):** One or more `EvidenceFileModel` records have `integrity_status` in `('CHANGED', 'MISSING', 'UNREADABLE', 'VERIFICATION_ERROR')`.
- **`GAP-009` (`RULE-GAP-CDR-MISSING-TS` v1.0.0, `MEDIUM`):** Accepted CDR records have `call_timestamp_utc IS NULL`.

## Limitations

- Missing evidence is never treated as proof of concealment or unlawful conduct.
- Counterparty CDR numbers frequently fall outside an investigation's authorized case scope without requiring CAF acquisition for every incidental contact.
