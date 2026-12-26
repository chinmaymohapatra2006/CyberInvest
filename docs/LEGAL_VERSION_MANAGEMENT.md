# Legal Version & Amendment Management

- **Immutable Versions:** `VersionManager.create_version_if_changed()` never overwrites historical provision text or prior versions. Updates insert a new row in `legal_provision_versions` linked to the new `LegalPackageModel`, flip `is_current`, and insert a transition entry in `legal_amendments`.
- **Historical Resolution:** `VersionManager.resolve_for_date(session, provision_id, incident_date)` selects the version active on `incident_date` when date windows differ.
- **Duplicate Deduplication:** Identical provisions across packages share canonical `provision_sha256` and do not create redundant version history rows.
- **Legacy vs. New Codes:** IPC 1860 (`effective_to = 2024-06-30`, `repealed_or_superseded = True`) and BNS/BNSS/BSA (`effective_from = 2024-07-01`) coexist in storage with explicit `TRANSITIONAL` / `PRE_COMMENCEMENT` flags for Legal Cell verification.
