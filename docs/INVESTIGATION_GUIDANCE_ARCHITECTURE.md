# Explainable Investigation Guidance Engine Architecture

## Purpose & Design Philosophy

`backend/app/guidance/` provides CyberInvest AI's deterministic, rule-based investigation guidance subsystem. It inspects verified case evidence, processing states, OCR review statuses, integrity checks, and Prompt 9 deterministic analysis outputs without using AI language models, guilt heuristics, or automated external outreach.

## Separated Modules

1. `contracts.py`: Core enums (`RecommendationStatus`, `GuidancePriority`, `GuidanceQuestionType`), immutable dataclasses, and `check_neutral_wording()`.
2. `completeness.py` (`CaseCompletenessAssessor`): Evaluates evidence availability (`CDR`, `IPDR`, `CAF`, `BANK`, `SCANNED_OCR`), unprocessed files, OCR review requirements, unconfirmed mappings, rejected records, and integrity status without assigning artificial percentage scores.
3. `gaps.py` (`EvidenceGapDetector`): Evaluates deterministic rules `GAP-001` through `GAP-009` linking gaps to source file/row/page provenance.
4. `data_quality.py` (`DataQualityService`): Identifies cross-record contradictions (conflicting CAF subscriber names, CAF vs CDR IMEI mismatches, duplicate-looking CDRs, ambiguous DR/CR bank entries, rejected rows, unreviewed OCR, and integrity changes) preserving both conflicting records untouched.
5. `rules.py` (`GuidanceRuleRegistry`): Versioned rule catalog (`1.0.0`).
6. `prioritization.py` (`GuidancePrioritizer`): Explainable criteria-based tiering (`CRITICAL`/`HIGH`/`MEDIUM`/`LOW`) with explicit human-readable rationales.
7. `validation.py` (`RecommendationValidator`): Enforces neutrality, non-empty limitations/triggers, and verified provenance prior to persistence.
8. `recommendations.py` (`RecommendationGenerator`): Combines completeness, gaps, data quality, and Prompt 9 `AnalysisResultModel` correlations into actionable verification steps.
9. `questions.py` (`DeterministicQuestionHandler`): Answers structured investigation questions (`MISSING_INFORMATION`, `RECORDS_NEEDING_REVIEW`, `NEXT_VERIFICATION_STEPS`, `RECORD_INCONSISTENCIES`, `UNPROCESSED_FILES`, `UNVERIFIED_OBSERVATIONS`) and explicitly marks open-ended unsupported queries `UNSUPPORTED`.
10. `repository.py` (`GuidanceRepository`): Preserves IO status/priority decisions across re-assessments and writes append-only `RecommendationStatusHistoryModel` and `InconsistencyReviewHistoryModel` entries.
11. `service.py` (`GuidanceService`): Coordinates case authorization, RBAC (`Permission.INVESTIGATION_GUIDANCE`), execution, and append-only `AuditService` logging.
12. `backend/app/api/v1/guidance.py`, `backend/app/agent/tools.py`, `frontend/src/features/guidance/CaseGuidancePage.tsx`: REST APIs, 7 Prompt 8 agent tools, and IO guidance dashboard.
