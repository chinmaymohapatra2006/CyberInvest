# Evidence Intake & Security Testing (`backend/tests/` & `frontend/src/tests/`)

## Backend Test Suites

- `tests/test_evidence_filesystem_and_hashing.py`:
  - Traversal, relative root, null bytes, UNC paths, ADS, reserved device names, missing/non-dir checks, symlink escape, and Windows NTFS junction (`mklink /J`) escape tests.
  - NIST SHA-256 empty and `"abc"` test vectors, multi-chunk streaming, and size limit enforcement.
  - `CSV`, `XLSX`, `XLS`, `PDF` (text & image capability hints), `IMAGE`, `TEXT`, `UNSUPPORTED`, extension/signature mismatch, and 0-byte edge cases.
- `tests/test_evidence_intake_and_isolation.py`:
  - Manual folder assignment (no auto-creation), confirmation requirements, reassignment history preservation, and Admin `403` / foreign IO `404` checks.
  - Nested & duplicate-filename scanning, hash reverification, tampered-file (`CHANGED`) baseline preservation, `MISSING` detection, change acknowledgement gating, classification updates, and selection gating.
  - Scan limits, interrupted scan recovery, DB composite foreign-key cross-case rejection, and non-leakage of evidence contents in `audit_events`.

## Frontend Test Suites

- `src/tests/Evidence.test.tsx`: Verifies `CaseEvidencePage` folder display, scan status, inventory table, SHA-256 reverification call, and file selection toggle.
