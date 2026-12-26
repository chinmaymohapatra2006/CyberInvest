# Investigation Document, Official Letter & Email Draft Generation Architecture

## Overview

`backend/app/documents/` implements CyberInvest AI's deterministic, human-confirmed document generation module without AI language models, cloud APIs, or automatic outbound communications.

## Module Responsibilities

- `contracts.py`: Canonical disclaimer constants (`REQUIRED_REPORT_DISCLAIMER`), enums (`DocumentType`, `DocumentFormat`, `DocumentStatus`), and `DocumentRenderModel`.
- `escaping.py`: Input injection validator (`assert_no_template_injection`), untrusted evidence text neutralizer (`sanitize_evidence_text`), and deterministic OS-safe filename builder (`sanitize_output_filename`).
- `templates.py` (`TemplateManager`): Versioned, database-synced built-in templates for English (`en`) and Tamil (`ta`) spanning `REPORT` (`RPT-CASE-INV`), `OFFICIAL_LETTER` (`LTR-TELECOM-INFO`, `LTR-BANK-INFO`, `LTR-AUTHORITY-GEN`), and `EMAIL_DRAFT` (`EML-OFFICIAL-DRAFT`).
- `provenance_resolver.py` (`ReportProvenanceResolver`): Queries strictly case-scoped facts (Case metadata, evidence hashes, CSV/Excel/PDF extracted rows, `PROCESSED EXTRACT (OCR)` details, Prompt 9 statistics vs indicators, Prompt 10 recommendations/gaps/inconsistencies, Prompt 11 legal references, and Case history) and computes a canonical `source_fingerprint_sha256` to invalidate stale previews if source data changes before finalization.
- `builders.py`: Deterministic section mappers preserving factual distinctions (`OBSERVED_FACT`, `CALCULATED_STATISTIC`, `POTENTIAL_INDICATOR`, `DATA_INCONSISTENCY`, `RECOMMENDATION`). Report disclaimers are strictly separated from Official Letters and Email Drafts.
- `renderers/`:
  - `pdf_renderer.py`: PyMuPDF (`fitz`) multi-page PDF generator supporting Tamil Unicode (`Nirmala.ttc` where installed) without JavaScript or macros.
  - `docx_renderer.py`: Macro-free OOXML `.docx` ZIP package generator using XML escaping (`xml.sax.saxutils.escape`).
  - `text_renderer.py`: Plain-text UTF-8 generator for offline Email Drafts.
- `storage.py` (`DocumentStorageService`): Writes finalized artifacts atomically inside `AppSettings.documents_output_dir` (or `__cyberinvest_generated_docs__`), blocks overlap with assigned case evidence folders, verifies written SHA-256 hashes, and never overwrites existing document versions.
- `service.py` (`DocumentGenerationService`) & `backend/app/api/v1/documents.py`: Enforces `Permission.REPORT_GENERATE` + case isolation, preview confirmation, version superseding (`regenerate_document`), download streaming, and `AuditService` logging.
