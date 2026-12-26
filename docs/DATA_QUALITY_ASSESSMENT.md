# Data Quality & Cross-Record Contradiction Assessment

Implemented in `backend/app/guidance/data_quality.py` (`DataQualityService`) and `backend/app/guidance/completeness.py` (`CaseCompletenessAssessor`).

## Detected Contradictions & Quality Issues

- **`CONFLICTING_SUBSCRIBER_INFO`:** Multiple CAF records inside the same case report differing `subscriber_name` values for the same normalized phone number. Both CAF sources (filename, page/row, SHA-256) are preserved and displayed side-by-side.
- **`INCONSISTENT_IMEI_VALUES`:** CAF `imei_at_activation` differs from handset IMEI(s) observed in case CDR rows.
- **`DUPLICATE_LOOKING_RECORDS`:** Multiple CDR rows match identically on calling number, called number, UTC timestamp, and duration.
- **`AMBIGUOUS_BANK_DIRECTION`:** Bank rows flagged `dr_cr_ambiguous = True` by deterministic parsing.
- **`UNRESOLVED_VALIDATION_ERRORS`:** Presence of rows rejected into `evidence_rejected_records`.
- **`UNREVIEWED_OCR_RESULTS`:** OCR pages remaining in `PENDING_REVIEW` or `UNREVIEWED` state.
- **`INTEGRITY_WARNINGS`:** Evidence files with `CHANGED`, `MISSING`, `UNREADABLE`, or `VERIFICATION_ERROR` status.

## Non-Destructive Review Workflow

Conflicts are **never resolved or merged automatically**, and original evidence is never modified. Investigating Officers mark issues verified via `PATCH /inconsistencies/{issue_id}/review` with optional notes, appending an immutable `InconsistencyReviewHistoryModel` record and `GUIDANCE_INCONSISTENCY_REVIEWED` audit event.
