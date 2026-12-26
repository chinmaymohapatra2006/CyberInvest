# Document Templates, Storage Isolation & Security Controls

## 1. Access Control & Case Isolation

- **Role Boundary:** Protected solely by `Permission.REPORT_GENERATE` (assigned only to `Role.IO`). `Role.ADMIN` receives `HTTP 403` across all `/api/v1/documents/*` and `/api/v1/cases/{case_id}/documents/*` routes.
- **Anti-IDOR:** Every case document request validates `CaseAuthorizationService.authorize_case_access()`. Cross-IO probes or manipulated document IDs return uniform `404`.

## 2. Template & Content Injection Safety

- No `eval`, Jinja evaluation, raw HTML rendering, macros (`vbaProject.bin`), or arbitrary filesystem paths exist in templates.
- `assert_no_template_injection()` rejects `{{`, `{%`, `${`, `<script`, `__import__`, and formula prefixes cleanly before preview generation (`DOC_GENERATION_FAILED` audited).
- Official Letters and Email Drafts strictly require `sensitive_identifiers_confirmed == True` before embedding phone/account/UTR numbers or confidential case details.

## 3. Evidence Preservation & Scanner Exclusion

- `DocumentStorageService.assert_not_inside_evidence_folders()` rejects storage roots overlapping any `EvidenceFolderAssignmentModel`.
- `FileInventoryService.execute_scan()` (`backend/app/evidence/inventory.py`) explicitly skips `__cyberinvest_generated_docs__` and configured `documents_output_dir` paths during folder scans.
- Regenerating a finalized document creates a new immutable `version_number` and marks the prior document `is_superseded = True` while keeping all earlier files and SHA-256 hashes intact.

## 4. Audit Events Recorded

`DOC_GENERATION_REQUESTED`, `DOC_PREVIEW_CREATED`, `DOC_FINALIZED`, `DOC_EXPORTED`, `DOC_PREVIEW_INVALIDATED`, and `DOC_GENERATION_FAILED` are appended via `AuditService` with actor, case ID, document ID, template version, and SHA-256 without logging sensitive case contents.
