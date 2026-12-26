# CyberInvest AI — Phase 1 MVP Demonstration Walkthrough

This walkthrough uses the synthetic files in [demo/synthetic_dataset/](../demo/synthetic_dataset/README_SYNTHETIC.md) to demonstrate the complete deterministic investigation workflow without requiring a language model or cloud connection.

## Step 1 — Administrator Provisioning (`ADMIN`)

1. Sign in as the bootstrapped `ADMIN` account at `http://127.0.0.1:5173/login`.
2. Navigate to **Manage Accounts** (`/admin/accounts`) and create an Investigating Officer account (`role = IO`, e.g., `io_demo`).
3. Verify separation of duties: attempt to browse `/io/cases` or open `/api/v1/cases` as `ADMIN` — the backend returns `HTTP 403`.
4. Navigate to **View Audit Log** (`/admin/audit`) to observe the `chain_valid` cryptographic hash-chain status and CSV/JSON export controls.
5. Sign out of the Admin session.

## Step 2 — Case Creation & Evidence Intake (`IO`)

1. Sign in as `io_demo` (`IO`). You land on the IO Cases dashboard (`/io/cases`).
2. Create a new case (e.g., Crime Number `CR-2026-DEMO-01`, Station `Chennai Cyber PS`, District `Chennai`, Incident Date `2026-01-10`).
3. Open **Evidence Intake** (`/io/cases/{caseId}/evidence`).
4. Manually assign the local synthetic folder (`...\demo\synthetic_dataset`) with explicit confirmation.
5. Trigger an evidence folder scan. Review the inventoried CSVs (`cdr_synthetic.csv`, `bank_synthetic.csv`, `caf_synthetic.csv`, `ipdr_synthetic.csv`), their computed `SHA-256` baseline hashes, and select the files you wish to process.
6. Click **Verify SHA-256** on any file to verify original evidence integrity (`MATCH`).

## Step 3 — Controlled Parsing & OCR Verification

1. Click **Process Selected Evidence** (`/io/cases/{caseId}/processing`).
2. Preview and confirm the column mappings for `CDR`, `BANK`, `CAF`, and `IPDR`, then confirm and execute the parsing job.
3. Inspect accepted normalized records (with row numbers and SHA-256 source provenance) and any rejected/warning rows.
4. For scanned PDFs or images (if present in a test folder), open **Local OCR** (`/io/cases/{caseId}/ocr`), inspect Tesseract/language pack availability (`eng` / `tam`), explicitly start OCR, review low-confidence pages, and accept or save corrected versions labeled `PROCESSED EXTRACT (OCR)`.

## Step 4 — Investigation Chat, Deterministic Analysis & Guidance

1. Open **Investigation Chat** (`/io/cases/{caseId}/chat`).
   - Run a supported deterministic command (e.g., summary / case status or `/profile 9000000001`).
   - Submit an unsupported free-form natural-language question to observe the honest fallback (`MODEL_UNAVAILABLE` — Phase 1 deterministic mode does not invent AI answers).
2. Open **Investigation Analysis** (`/io/cases/{caseId}/analysis`).
   - Run **Number Profile** for `9000000001`, **IMEI/IMSI Analysis**, **Bank Analysis**, and **CDR-Bank Correlation**.
   - Confirm every statistic retains source file + row references and uses neutral investigative language.
3. Open **Investigation Guidance** (`/io/cases/{caseId}/guidance`).
   - Run assessment to see missing CAF coverage for `9000000003` / `9000000004`, data completeness counts, and prioritized verification recommendations. Accept or review a recommendation and inspect its audit trail.

## Step 5 — Legal Reference Lookup & Document Generation

1. Open **Legal References** (`/io/cases/{caseId}/legal`).
   - Search for `66D` (`IT Act, 2000`) or `318` (`BNS`) and run a Case Legal Advisory with selected facts.
   - Verify the Legal Cell review notice and official statutory source attribution (`India Code` / `Gazette of India` in seeded package `legal-in-cyber-v1.0.0`).
2. Open **Reports & Letters** (`/io/cases/{caseId}/documents`).
   - Preview and finalize a **Standard Cybercrime Investigation Report (`RPT-CASE-INV`)** in `PDF` or `DOCX`.
   - Download the finalized artifact, confirm the required disclaimer (`"This document is a processed extract. Original files are preserved unaltered."`), verify its document SHA-256, and generate a follow-up official telecom/bank letter draft (`LTR-TELECOM-INFO` / `LTR-BANK-FREEZE`).
3. Reopen the case from `/io/cases` to verify persisted history, document versions, and non-modification of `demo/synthetic_dataset/`.
