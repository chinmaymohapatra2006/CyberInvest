# Controlled Deterministic Tool Registry (`TOOL_REGISTRY.md`)

`ControlledToolRegistry` (`backend/app/agent/registry.py`) uses a static allowlist (`build_default_tool_registry` in `backend/app/agent/tools.py`). Arbitrary SQL, shell commands, Python evaluation, unrestricted filesystem access, dynamic tool registration, and external network requests are prohibited.

## Registered Tools (`v1.0.0`)

| Tool ID | Required Permission | Input Schema | Timeout | Purpose |
| --- | --- | --- | --- | --- |
| `case.summary` | `CASE_ACCESS` | `EmptyToolInput` | 10s | Returns authorized case metadata and status. |
| `evidence.list` | `EVIDENCE_PROCESS` | `ListEvidenceInput` (`limit` 1..50) | 10s | Lists inventoried files, integrity, and selections. |
| `evidence.metadata` | `EVIDENCE_PROCESS` | `EvidenceMetadataInput` (`evidence_file_id`) | 10s | Returns hash baseline & observation count for one file. |
| `processing.jobs` | `EVIDENCE_PROCESS` | `EmptyToolInput` | 10s | Lists structured parsing job summaries for the case. |
| `parsing.counts` | `EVIDENCE_PROCESS` | `EmptyToolInput` | 10s | Aggregates CDR, IPDR, CAF, BANK, and Rejected counts. |
| `ocr.status` | `EVIDENCE_PROCESS` | `EmptyToolInput` | 10s | Summarizes OCR jobs, low-confidence pages, and IO acceptance. |
| `evidence.citations` | `EVIDENCE_PROCESS` | `EmptyToolInput` | 10s | Returns verified file baselines & verified OCR citations. |

Every invocation passes through `ToolPermissionValidator` and Pydantic `extra="forbid"` input/output validation before execution.
