# Evidence Classification & Selection (`app/evidence/classification.py`, `selection.py`)

## Conservative Classification

- Categories: `CDR`, `IPDR`, `CAF`, `BANK`, `OTHER`.
- `suggest_classification()` only suggests `CDR`, `IPDR`, `CAF`, or `BANK` when compatible file categories match explicit filename/path cues; otherwise defaults to `OTHER` (`SYSTEM_SUGGESTION`). CyberInvest AI makes no claim of understanding file contents during inventory.
- `PATCH /api/v1/cases/{case_id}/evidence/files/{file_id}/classification` allows authorized IOs to `CONFIRM` (`IO_CONFIRMED`) or `CORRECT` (`IO_CORRECTED`) classifications, emitting `EVIDENCE_CLASSIFICATION_UPDATED` audit events.

## File Selection for Future Processing

- `POST /api/v1/cases/{case_id}/evidence/selections` records case-scoped selections (`evidence_selections`) without initiating parsing or modifying files.
- Blocks selection of `MISSING`, `UNREADABLE`, `VERIFICATION_ERROR`, or unacknowledged `CHANGED` files.
- Emits `EVIDENCE_FILE_SELECTED` / `EVIDENCE_FILE_DESELECTED` audit events.
