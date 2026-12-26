# Legal Reference Testing Coverage

- **Unit Tests (`backend/tests/test_legal_units.py`):**
  - Verifies official domain allowlisting vs blog rejection and `http://` rejection.
  - Verifies SHA-256 package tampering detection, executable key rejection, duplicate detection, and 180-day `OUTDATED` staleness threshold.
  - Verifies `PRE_COMMENCEMENT`, `INDETERMINATE`, and `TRANSITIONAL` behavior.
- **Integration & Security Tests (`backend/tests/test_legal_integration_and_security.py`):**
  - Verifies `Role.ADMIN` `403` on searches & case references and `Role.IO` `403` on package install.
  - Verifies fabricated section (`BNS 9999`) returns clean `404` without generating fake citations.
  - Verifies case advisory formatting, `SYSTEM_CURATED_OFFICIAL_SUMMARY_NOT_VERBATIM` labeling, mark-for-review workflow, and cross-IO `404` isolation.
  - Verifies multi-version amendment installation preserves prior versions, rejects bad integrity seals (`422`), flags aged packages `OUTDATED`, executes `legal.search` agent tool, and verifies all 8 audit event types.
- **Frontend Tests (`frontend/src/tests/Legal.test.tsx`):** Confirms `CaseLegalPage` disclaimer, search display, and advisory submission.
