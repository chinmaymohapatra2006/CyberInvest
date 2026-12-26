# Authorized Cross-Case Common-Identifier Discovery (`CROSS_CASE_CORRELATION`)

Implemented in `AnalysisDataRetriever.list_authorized_cases_for_io`, `fetch_cross_case_identifiers`, and `correlate_cross_case_authorized`.

## Mandatory Authorization & Zero-Leakage Guarantee

1. **Separate Permission Gate:** Requires both `Permission.INVESTIGATION_ANALYSIS` and `Permission.CROSS_CASE_CORRELATION`. `ADMIN` receives `403`.
2. **Pre-Query Case Scoping:** Before any evidence table is touched, `CaseAuthorizationService` / `CaseAssignmentModel` resolves **only** `case_id` rows where the authenticated IO holds an active assignment (`is_active = True`).
3. **Filtered SQL Queries:** `ParsedCdrRecordModel`, `ParsedIpdrRecordModel`, `ParsedCafRecordModel`, and `ParsedBankTransactionModel` are queried with `.where(case_id.in_(authorized_case_ids))`. Unauthorized cases are never scanned, counted, or returned in metadata or error messages.
4. **No Auto-Merging:** Results remain informational discoveries anchored to an authorized case; cases stay strictly isolated and are never linked or merged automatically.

## Supported Identifiers & Ambiguity Policy

- Indexes normalized values across: `PHONE`, `IMEI`, `IMSI`, `BANK_ACCOUNT`, `UPI_ID`, `IP_ADDRESS`, and `NAME`, preserving original `raw_values` and per-case `AnalysisSourceRef` citations (including each authorized `crime_number`, filename, row/page, and baseline SHA-256).
- **Ambiguity Flagging (`is_ambiguous = True`):** `NAME` and `IP_ADDRESS` collisions are flagged with an explicit note explaining common homonyms and CGNAT public IP sharing.
- **Audit Trail:** Every run logs `CROSS_CASE_CORRELATION_EXECUTED` with actor ID, anchor case ID, scanned record count, and match count without logging sensitive identifier values in plaintext logs.
