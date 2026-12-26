# Guidance Testing Strategy & Coverage

## 1. Unit Tests (`backend/tests/test_guidance_units.py`)

- Validates `GuidanceRuleRegistry` definitions and versions (`1.0.0`).
- Verifies transparent criteria resolution in `GuidancePrioritizer`.
- Confirms `RecommendationValidator` enforces neutral wording (blocking accusatory phrases) and rejects unverified source provenance.
- Tests `DeterministicQuestionHandler` across structured question categories and verifies unsupported open-ended queries return `supported = False` with zero invented answers.

## 2. Integration, Security & History Tests (`backend/tests/test_guidance_integration_and_security.py`)

- Seeds a complete synthetic multi-evidence case with `CHANGED` integrity files, unparsed files, low-confidence unreviewed OCR, rejected parse rows, duplicate CDRs, missing timestamps, conflicting CAF names, CAF/CDR IMEI mismatch, incomplete bank/IPDR rows, and Prompt 9 correlations.
- Verifies `CaseCompletenessAssessor` counts, all expected `GAP-002`..`GAP-009` detections, and preservation of conflicting source citations during contradiction review.
- Verifies status transitions (`ACCEPTED`), mandatory priority-override explanations (`422` when too short), preservation of IO decisions across subsequent assessments, `ADMIN` `403` denial, cross-IO `404` IDOR isolation, Prompt 8 agent tool execution (`guidance.recommendations`), and full `AuditService` event emission.

## 3. Database & Frontend Tests

- `backend/tests/test_database.py`: Verifies `0009_investigation_guidance` upgrade and clean downgrade to `base` plus absence of deferred `investigation_reports` tables.
- `frontend/src/tests/Guidance.test.tsx`: Verifies `CaseGuidancePage` rendering, status transition actions, and honest UI handling of unsupported queries.
