# CAF Parsing Specification (`caf.py`)

## Supported Source Formats
- Tabular: `CSV`, `XLSX`, `XLS` (`*_caf_parser` v1.0.0)
- Text-based PDF: `PDF` (`pdf_caf_parser` v1.0.0 via `pypdf`)
- **OCR Exclusion**: Scanned PDFs with no extractable embedded text raise `FormatRequiresOcrError` (`REQUIRES_OCR` file summary status). Image files are likewise marked `REQUIRES_OCR`. No OCR engine is implemented or simulated in Prompt 6.

## Extracted & Normalized Fields (`parsed_caf_records`)
- `subscriber_name`, `father_or_spouse_name`
- `dob_raw`, `dob_norm`
- `address`, `id_type`, `id_number`
- `mobile_number_raw`, `mobile_number_norm`
- `sim_number`, `iccid`, `imei_at_activation` (all preserved via `clean_identifier` so leading zeros are never stripped)
- `activation_date_raw`, `activation_date_norm`
- `operator_name`, `circle_name`
- `is_uncertain` flag & `extra_fields`

## Validation Rules (`validate_caf_fields`)
- `CAF_MIN_IDENTITY` (`REJECTED`): Neither mobile number nor subscriber name is present.
- `CAF_REVIEW_REQUIRED` (`NEEDS_REVIEW`): Marked `is_uncertain` (for example sparse PDF key-value extraction yielding fewer than 4 populated fields) or extraction warnings present. Missing subscriber fields are never fabricated.
