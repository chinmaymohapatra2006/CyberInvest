# Offline Legal Reference & Advisory Architecture

`backend/app/legal/` implements CyberInvest AI's offline, version-aware Indian legal-reference and advisory subsystem without external runtime network queries or AI model generation.

## Independent Modules

- `contracts.py`: `LEGAL_DISCLAIMER`, `LEGAL_CELL_WARNING`, `ApplicabilityResult`, `PackageVerificationResult`, `ProvisionSearchResult`, `PACKAGE_STALENESS_DAYS = 180`.
- `sources.py` (`LegalSourceRegistry`): Allowlists official domains (`indiacode.nic.in`, `egazette.gov.in`, `mha.gov.in`, `meity.gov.in`, `dot.gov.in`, `trai.gov.in`, `fiuindia.gov.in`) and rejects unofficial blogs or non-HTTPS URLs.
- `acts_repo.py` (`LegalActRepository`) & `provisions_repo.py` (`LegalProvisionRepository`): Canonical persistence and exact `(act_code, section_number)` lookup.
- `versions.py` (`VersionManager`) & `amendments.py` (`AmendmentManager`): Immutable historical provision versions (`legal_provision_versions`) and append-only amendment transitions (`legal_amendments`).
- `applicability.py` (`ApplicabilityAnalyzer`): Date, commencement (`2024-07-01` for BNS/BNSS/BSA), repeal, partial commencement, and missing-fact indeterminacy handling.
- `search.py` (`LegalSearchService`): Parameterized SQL + keyword/topic offline search anchored to stored verified versions.
- `package_security.py` (`LegalPackageVerifier`) & `update_manager.py` (`LegalUpdateManager`): Canonical SHA-256 manifest + integrity seal verification, duplicate detection, executable key blocking, and Admin-only update installation.
- `case_advisory.py` (`CaseLegalReferenceService`) & `service.py` (`LegalReferenceService`): 10-field structured case advisory integrating Prompt 10 `CaseCompletenessAssessor`, strict RBAC (`LEGAL_REFERENCE_VIEW` / `LEGAL_PACKAGE_MANAGE`), case isolation, and `AuditService`.
