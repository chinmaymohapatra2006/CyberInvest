# Column Mapping & Format Variation (`column_mapping.py`)

## Header Detection Strategy
Provider exports and bank statements frequently prepend report titles, date ranges, and blank separators above the actual tabular header. `detect_headers_and_suggest_mapping(rows, category=...)`:
1. Scans up to the first 25 non-empty rows.
2. Normalizes header candidate strings via lowercase underscore canonicalization.
3. Scores each candidate row by recognized alias matches for the IO-confirmed `EvidenceClassification` (`CDR`, `IPDR`, `CAF`, `BANK`).
4. Selects the highest-scoring header row (`header_row_index`, 1-based) and deterministically deduplicates blank or repeated column titles (`col_1`, `hdr_2`).

## Confidence, Ambiguity & IO Override Workflow
- `HIGH`: Unique exact alias match to a canonical field.
- `MEDIUM`: Unique substring match (`len(alias) >= 4`).
- `LOW` (`ambiguous_fields`): Multiple columns match the same canonical field, or a `BANK` statement has a single `amount` column without `dr_cr_indicator` (`dr_cr_interpretation`).
- **Persistence**: Saving an IO-reviewed mapping via `PUT /api/v1/cases/{case_id}/processing/files/{file_id}/mapping` creates a new versioned row in `evidence_column_mappings` (`is_confirmed=True`, `mapping_version += 1`) linked by `mapping_id` and `mapping_version` inside `evidence_processing_file_summaries`. Source evidence files are never modified.
