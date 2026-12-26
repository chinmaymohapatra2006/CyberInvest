# Legal Applicability & Investigation Limitations

- **Reference Support Only:** The subsystem provides verifiable legal metadata for human consideration; it never makes automated offence determinations, guilt conclusions, or section assignments.
- **Incident-Date Dependency:** `ApplicabilityAnalyzer` flags `INDETERMINATE` whenever incident date or jurisdiction is absent, `PRE_COMMENCEMENT` when incident date precedes `2024-07-01` (or amendment effective date), and `PARTIALLY_COMMENCED` when statutory commencement is staggered (e.g., Telecommunications Act, 2023).
- **Legal Cell Review:** All case-linked advisories retain `requires_legal_cell_review = True` and attach both `LEGAL_CELL_WARNING` and the mandatory persistent `LEGAL_DISCLAIMER`.
- **No Unverified Citations:** Unknown sections or unsupported legal reasoning questions return honest unavailability notices (`404 LEGAL_PROVISION_NOT_FOUND` / tool error) without generating text.
