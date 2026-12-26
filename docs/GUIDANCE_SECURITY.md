# Guidance Subsystem Security Architecture

## 1. Access Control & Case Isolation

- **Role Separation:** `Permission.INVESTIGATION_GUIDANCE` is assigned strictly to `Role.IO` (`backend/app/security/authorization.py`). `Role.ADMIN` receives `HTTP 403` on all guidance API routes and guidance Prompt 8 chat tools.
- **Anti-IDOR Boundary:** Every endpoint and agent tool authorizes case ownership/assignment through `CaseAuthorizationService.authorize_case_access()`, returning uniform `404 CASE_NOT_FOUND` for unassigned or non-existent case UUIDs.
- **Database Isolation:** `guidance_recommendation_history` and `guidance_inconsistency_reviews` enforce composite `(parent_id, case_id)` foreign keys preventing cross-case references.

## 2. Rule & Input Safety

- **Static Versioned Catalog:** Only predefined rules inside `GuidanceRuleRegistry` can execute; external rule injection or arbitrary rule expressions are prohibited.
- **Schema Validation & Bounds:** Pydantic `extra="forbid"` schemas restrict input lengths and query scopes (`guidance/gaps.py` & `data_quality.py` apply `.limit()` bounds on record inspections).
- **Provenance Enforcement:** `RecommendationValidator` rejects any source reference carrying `provenance_verified == False`.

## 3. Immutable History & Audit Trail

- `RecommendationStatusHistoryModel` and `InconsistencyReviewHistoryModel` preserve historical decisions across re-assessments.
- Append-only `AuditService` records: `GUIDANCE_ASSESSMENT_STARTED`, `GUIDANCE_ASSESSMENT_COMPLETED`, `GUIDANCE_RECOMMENDATION_GENERATED`, `GUIDANCE_RECOMMENDATION_VIEWED`, `GUIDANCE_RECOMMENDATION_ACCEPTED`, `GUIDANCE_RECOMMENDATION_DISMISSED`, `GUIDANCE_RECOMMENDATION_COMPLETED`, `GUIDANCE_PRIORITY_CHANGED`, `GUIDANCE_INCONSISTENCY_REVIEWED`, and `GUIDANCE_EXPLANATION_ADDED` without logging sensitive case contents.
