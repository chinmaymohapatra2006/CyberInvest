# Evidence Parsing Security Controls (`PARSING_SECURITY.md`)

## Untrusted Input Defenses
1. **Read-Only Access & Baseline SHA-256 Verification**: Source files are opened exclusively via Prompt 5's `SafeFileAccessService` (`O_RDONLY`, symlink/junction/traversal/ADS blocked). Before parsing, `IntegrityVerificationService.verify_file_by_id` recomputes SHA-256; files with `CHANGED` (`INTEGRITY_MISMATCH`), `MISSING`, or unverified hashes are blocked from parsing.
2. **ZIP Bomb & Zip-Slip Prevention**: `validate_format_before_parse` inspects XLSX ZIP central directories before `openpyxl` opens the archive, rejecting member paths containing `..` or leading slashes, archives exceeding `5,000` entries, uncompressed totals above `parsing_max_xlsx_uncompressed_bytes` (default `128 MiB`), or compression ratios exceeding `parsing_max_xlsx_compression_ratio` (`50x`) on payloads over `1 MiB`.
3. **Strict Resource Bounds**: Configurable limits enforce `parsing_max_rows_per_file` (`250,000`), `parsing_max_columns` (`128`), `MAX_PDF_PAGES` (`2,000`), `parsing_max_concurrent_jobs` (`2`), and `parsing_max_job_duration_seconds` (`600`).
4. **No Code/Macro Execution & Safe PDF Library**:
   - `openpyxl.load_workbook(..., read_only=True, data_only=True)` reads cell values only and never evaluates formulas or VBA macros (`keep_vba` is not used).
   - Pure-Python `pypdf.PdfReader` parses PDF text streams; C/C++ native PDF engines are avoided to minimize memory-corruption attack surface.
5. **Authorization & Case Isolation**:
   - Only `IO` accounts with unlocked sessions and explicit file selections + `confirm_processing=True` may initiate parsing (`ADMIN` denied `403`).
   - Composite foreign keys `(job_id, case_id)` and `(evidence_file_id, case_id)` enforce case isolation in PostgreSQL and SQLite (`PRAGMA foreign_keys=ON`).
6. **Audit & Log Redaction**: Processing start/completion, mapping saves, cancellations, and record reviews emit tamper-evident `audit_events` metadata without phone numbers, account numbers, narrations, or subscriber names.

## Documented Residual Limitations
- Pure-Python spreadsheet/PDF parsing bounds memory and avoids macro execution, but does not replace OS-level process sandboxing for zero-day vulnerabilities inside third-party parser libraries (`openpyxl`, `xlrd`, `pypdf`).
- Matching SHA-256 confirms bytes match the Prompt 5 intake baseline; it does not independently prove external chain-of-custody prior to evidence intake.
- No guarantee of zero vulnerabilities is claimed.
