# Investigation Neutrality & Unbiased Guidance Policy

## Mandatory Principles

All deterministic guidance descriptions, gap messages, priorities, and structured Q&A outputs adhere to digital forensics neutrality standards:

- **Observation vs. Interpretation:** Separates raw database counts/mismatches (`triggering_observation`) from investigative context (`limitations`).
- **No Guilt or Attribution Conclusions:** `check_neutral_wording()` in `backend/app/guidance/contracts.py` blocks accusatory phrasing (e.g., `"is guilty"`, `"proves criminal"`, `"definitely responsible"`, `"suspect risk score"`, `"is a fraudster"`) inside `RecommendationValidator.validate_all()`.
- **No Conflation of Association & Causation:** Temporal CDR-Bank links explicitly carry the limitation: *"A time match does not prove a call caused or authorized a transaction."*
- **Alternative Explanations Preserved:** Subscriber mismatches note lawful SIM re-issues; shared IMEIs note second-hand devices; missing CAF/NAT records note incomplete acquisition rather than concealment.
- **No External Outreach:** The application never emails, queries, or dispatches notices to telecom carriers, ISPs, or banks automatically.
