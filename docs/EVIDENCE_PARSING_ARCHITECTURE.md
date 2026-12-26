# Evidence Parsing & Extraction Architecture (Prompt 6)

## Overview
CyberInvest AI Prompt 6 implements a deterministic, case-isolated evidence parsing and validation subsystem under `backend/app/parsing/` and `frontend/src/features/parsing/CaseProcessingPage.tsx`. No language models, OCR engines, image recognition, or external cloud services are invoked in this phase.

## Module Decomposition

| Module | Path | Responsibility |
| --- | --- | --- |
| Contracts | `backend/app/parsing/contracts.py` | Immutable `ProvenanceContext`, `TabularRow`, `PdfPageText`, `TextLineRecord`, `ParserLimits`, `ValidationOutcome`, and typed errors (`FormatParseError`, `FormatRequiresOcrError`, `ParseCancelledError`). |
| Format Safety Gate | `backend/app/parsing/format_validation.py` | Enforces file-size limits, zero-byte rejection, container signature mismatch checks, ZIP central-directory inspection (defeating XLSX ZIP bombs and zip-slip entries), and OCR-required gating for images. |
| Format Readers | `backend/app/parsing/readers/` | Isolated read-only stream readers: `CsvFormatReader`, `XlsxFormatReader`, `XlsFormatReader`, `PdfTextFormatReader` (`pypdf`), and `TextFormatReader`. |
| Column Mapping Engine | `backend/app/parsing/column_mapping.py` | Scans up to 25 preamble rows to locate true table headers, proposes canonical mappings with confidence/reason, flags ambiguities, and applies IO-saved overrides. |
| Normalization Layer | `backend/app/parsing/normalization.py` | Pure functions for phone numbers, ISO/numeric dates (flagging `DD/MM` vs `MM/DD` ambiguity), IPv4/IPv6 addresses, exact `Decimal` monetary values, and leading-zero identifier preservation. |
| Validation Rules | `backend/app/parsing/validation.py` | Independent rule evaluators producing `ACCEPTED`, `ACCEPTED_WITH_WARNINGS`, `REJECTED`, or `NEEDS_REVIEW` with rule codes and reasons. |
| Category Extractors | `backend/app/parsing/extractors/` | `cdr.py`, `ipdr.py`, `caf.py`, and `bank.py` extractors preserving `extra_fields` and full row/page references. |
| Parser Registry | `backend/app/parsing/registry.py` | Explicit allowlist mapping `(EvidenceCategory, EvidenceClassification)` to versioned `SelectedParserBinding` definitions. |
| Persistence Repository | `backend/app/parsing/repository.py` | Bounded batch inserts (`bulk_save_objects`) and paginated case-scoped queries for jobs, parsed records, warnings, and rejected records. |
| Job Orchestrator | `backend/app/parsing/job_manager.py` | Validates IO role, active unlocked session, case authorization, selection state, explicit `confirm_processing`, and pre-parse SHA-256 baseline before running sync/async jobs; supports cancellation and startup recovery (`recover_interrupted_jobs`). |
| ORM Models & Migration | `backend/app/database/parsing_models.py`, `backend/alembic/versions/0005_evidence_parsing.py` | Normalized tables with composite `(case_id, job_id)` and `(case_id, evidence_file_id)` foreign keys. |

## API Endpoints (`/api/v1/cases/{case_id}/processing`)
All endpoints require an active `IO` role, unlocked session, CSRF token (for state-changing routes), and `CaseAuthorizationService` verification (`ADMIN` receives `403`; foreign IOs receive uniform `404`):
- `POST /files/{file_id}/mapping-preview`
- `PUT /files/{file_id}/mapping`
- `POST /jobs`
- `GET /jobs`
- `GET /jobs/{job_id}`
- `POST /jobs/{job_id}/cancel`
- `GET /records`
- `GET /rejected`
