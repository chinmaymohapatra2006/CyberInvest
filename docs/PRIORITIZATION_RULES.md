# Transparent Recommendation Prioritization Rules

Implemented in `backend/app/guidance/prioritization.py` (`GuidancePrioritizer`).

## Explainable Criteria Tiers

No opaque numeric scoring, criminality weighting, or suspect-risk ranking exists anywhere in CyberInvest AI. Priority levels (`CRITICAL` > `HIGH` > `MEDIUM` > `LOW`) derive strictly from inspectable evidence-reliability criteria:

1. **Evidence Integrity Risk (`CRITICAL`):** Triggered when `EvidenceFileModel.integrity_status != 'MATCH'`. Downstream calculations cannot be trusted until original media is reverified.
2. **Data-Quality & Extraction Ambiguity (`HIGH`):** Triggered by rejected parse rows, unconfirmed/ambiguous column mappings, or ambiguous bank DR/CR rows.
3. **Unreviewed OCR Extracts (`HIGH`):** Triggered by `is_low_confidence` or `PENDING_REVIEW` OCR pages.
4. **Question Relevance (`HIGH`):** Elevates items matching the IO's explicitly chosen investigation question (`focus_question`).
5. **Missing Linked Source Records & Time Sensitivity (`MEDIUM`/`HIGH`):** Flags absent CAF subscriber info, IPDR NAT context, or UTR references.

Every recommendation stores a human-readable `priority_reason` explaining which criteria matched. Investigating Officers may override priority via `PATCH /recommendations/{id}/priority` with a mandatory explanation (recorded in `guidance_recommendation_history` and `audit_events`).
