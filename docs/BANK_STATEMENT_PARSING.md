# Bank Statement Parsing Specification (`bank.py`)

## Supported Source Formats
- Tabular: `CSV`, `XLSX`, `XLS` (`*_bank_parser` v1.0.0)
- Text-based PDF: `PDF` (`pdf_bank_parser` v1.0.0 via regex line extraction over `PdfTextFormatReader` pages; scanned PDFs are rejected cleanly with `OCR_REQUIRED`).

## Decimal-Safe Arithmetic & Extracted Fields (`parsed_bank_transactions`)
Monetary columns (`debit_amount`, `credit_amount`, `balance`) are parsed with `decimal.Decimal` (`NUMERIC(18, 2)`) and serialized cleanly without floating-point arithmetic.
- `txn_date_raw`, `txn_date_norm`, `txn_time_raw`
- `narration` (original narration text preserved verbatim)
- `debit_amount`, `credit_amount`, `balance`, `currency`
- `txn_mode`, `counterparty_name`, `account_reference`, `upi_id`, `utr_reference`

## Ambiguous Debit/Credit Protection
When a bank layout uses a single `amount` column without separate debit/credit columns:
- If `dr_cr_indicator` (or `DR`/`CR` suffix) explicitly identifies Debit vs Credit, `debit_amount` or `credit_amount` is populated deterministically.
- If no unambiguous Debit/Credit indicator exists (`dr_cr_ambiguous = True`), the parser does **NOT** guess Debit vs Credit; it classifies the record as `NEEDS_REVIEW` (`BANK_AMBIGUOUS_DR_CR`) for Investigating Officer verification.
- Missing balances are permitted; negative debit/credit values are rejected (`BANK_NON_NEGATIVE_AMOUNT`).
