# Scan Task Management (`app/evidence/scan_manager.py`)

## Task States

`QUEUED`, `RUNNING`, `COMPLETED`, `COMPLETED_WITH_WARNINGS`, `FAILED`, `CANCELLED`.

## Concurrency, Cancellation & Recovery

- **Per-Case & Global Limits:** Rejects duplicate concurrent scans on the same case (`409 SCAN_ALREADY_RUNNING`) and bounds global active scans via `evidence_max_concurrent_scans` (`429 RATE_LIMITED`).
- **Cancellation:** `POST /api/v1/cases/{case_id}/evidence/scans/{scan_id}/cancel` sets persistent `cancel_requested` and threading event flags checked between directory entries and streaming hash chunks.
- **Individual Error Isolation:** Unreadable or boundary-violating files are recorded as `UNREADABLE`/`ERROR` observations without terminating the rest of the inventory scan.
- **Startup Crash Recovery:** On FastAPI lifespan startup, `ScanTaskManager.recover_interrupted_scans()` marks any leftover `QUEUED` or `RUNNING` tasks as `FAILED` with an interruption summary so incomplete scans are never misreported as successful.
