# Legal Reference Subsystem Security Controls

- **RBAC Separation:**
  - `Permission.LEGAL_REFERENCE_VIEW`: `Role.IO` only. `Role.ADMIN` receives `403` on legal searches, provision details, and `/cases/{id}/legal/*`.
  - `Permission.LEGAL_PACKAGE_MANAGE`: `Role.ADMIN` only (package installation only; no arbitrary HTML or statutory text editor exists).
- **Case Isolation & Anti-IDOR:** Case-linked advisories verify `CaseAuthorizationService.authorize_case_access()`; cross-IO access returns uniform `404 CASE_NOT_FOUND`.
- **Parameterized Queries:** All lookups in `search.py`, `provisions_repo.py`, and `service.py` use SQLAlchemy parameterized statements.
- **Audit Events:** `LEGAL_SEARCH_EXECUTED`, `LEGAL_PROVISION_VIEWED`, `CASE_LEGAL_REFERENCE_REQUESTED`, `LEGAL_ADVISORY_GENERATED`, `LEGAL_PACKAGE_INSTALLED`, `LEGAL_PACKAGE_VERIFY_FAILED`, `LEGAL_PACKAGE_VERSION_CHANGED`, `LEGAL_REFERENCE_MARKED_REVIEW`.
