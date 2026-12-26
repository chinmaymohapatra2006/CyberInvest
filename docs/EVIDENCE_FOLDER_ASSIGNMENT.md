# Evidence Folder Assignment (`app/evidence/folder_assignment.py`)

## Workflow & Guarantees

- **Manual Assignment Only:** An authorized `IO` explicitly selects an existing local directory (`POST /api/v1/cases/{case_id}/evidence/folder` with `confirm_assignment=true`). CyberInvest AI never auto-creates, auto-assigns, moves, renames, or deletes evidence folders.
- **Single Active Folder per Case:** Enforced at the DB level by partial unique index `uq_ev_active_folder_per_case (case_id) WHERE assignment_status = 'ACTIVE'`.
- **Explicit Reassignment:** `POST /api/v1/cases/{case_id}/evidence/folder/reassign` requires `confirm_reassignment=true` and a `reason` (>=10 chars), marks the prior assignment `SUPERSEDED` (`superseded_at`, `superseded_by_id`), links `previous_assignment_id`, and emits `EVIDENCE_FOLDER_REASSIGNED`.
- **Safe API Views:** Ordinary folder and file responses expose `folder_name` and `relative_path` rather than unnecessary raw server filesystem paths.
