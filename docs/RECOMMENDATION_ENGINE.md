# Rule-Based Recommendation Engine

Implemented across `backend/app/guidance/rules.py`, `recommendations.py`, `validation.py`, `repository.py`, and `questions.py`.

## Recommendation Anatomy

Every `GuidanceRecommendationModel` row stores:

- Unique `id`, `case_id`, `recommendation_key`
- Versioned `rule_id` + `rule_version`
- `title`, `description`, `triggering_observation`, `reason`
- Verified `source_references_json` (`AnalysisSourceRef` objects preserving file, row/page, SHA-256)
- Ordered `suggested_steps_json`
- Transparent `priority` and `priority_reason`
- Explicit `limitations`
- Lifecycle `status` (`NEW`, `REVIEWED`, `ACCEPTED`, `DISMISSED`, `COMPLETED`)

## Preserved Decision History

Re-running an assessment syncs rule observations idempotently by `(case_id, recommendation_key)` **without overwriting** IO decisions:

- Reviewed/Accepted/Dismissed/Completed `status` is preserved.
- Manual IO `PRIORITY_CHANGED` overrides remain intact unless changed explicitly by the IO.
- All status and priority updates append immutable entries to `guidance_recommendation_history` alongside explanations.

## Structured Question Handling & Unsupported Queries

`DeterministicQuestionHandler` maps explicit investigation questions (`MISSING_INFORMATION`, `RECORDS_NEEDING_REVIEW`, `NEXT_VERIFICATION_STEPS`, `RECORD_INCONSISTENCIES`, `UNPROCESSED_FILES`, `UNVERIFIED_OBSERVATIONS`) to live case data and gaps. Open-ended queries outside deterministic rules return `supported = False` with zero invented answers.
