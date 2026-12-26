# CyberInvest AI — Agent Architecture (Deterministic Core)

## 1. Design Philosophy: Deterministic Agent First

CyberInvest AI builds the **AI Agent System (Layer C)** independently of any language model. During Phase 1 and Phase 2, every workflow—from evidence inventory and cryptographic hashing to parsing, correlation, and structured document generation—runs deterministically via explicit workflow definitions and strongly typed Python tools.

**Explicit Non-Goals:**
- No LangChain, LangGraph, CrewAI, AutoGen, or generic autonomous-agent loops.
- No multi-agent swarms.
- No unrestricted shell, SQL, or filesystem tools.
- No fake LLM responses or hardcoded "AI chat" theater.

---

## 2. Core Components of Layer C

```mermaid
stateDiagram-v2
    [*] --> PENDING : submit_workflow()
    PENDING --> VALIDATING : AgentController picks task
    VALIDATING --> RUNNING : AuthZ + Case + Schema checks pass
    VALIDATING --> FAILED : Validation or AuthZ error
    RUNNING --> PAUSED : pause_task() at step boundary
    PAUSED --> RUNNING : resume_task() after re-auth/verify
    RUNNING --> CANCELLED : cancel_task() via CancellationToken
    PAUSED --> CANCELLED : cancel_task()
    RUNNING --> COMPLETED : All deterministic steps pass
    RUNNING --> FAILED : Tool error / Integrity mismatch
    RUNNING --> INTERRUPTED : Process crash / unclean shutdown
    INTERRUPTED --> RUNNING : resume_task() after evidence re-hash
```

### 2.1 `AgentController`
- Single entry point into Layer C from Layer B (`api`).
- Accepts **only** a backend-verified `AuthorizedContext` (`actor_id`, `role == 'IO'`, `case_id`, `session_id`), a `workflow_name` (or approved `ToolProposal` in Phase 3+), and typed workflow parameters.
- Never accepts raw `user_id`, `role`, or filesystem paths from untrusted callers without re-validating against `AuthorizationService` and `CaseService`.

### 2.2 `ToolRegistry`
- Static, explicitly registered catalog of approved investigation tools (`register_builtin_tools()`). Dynamic runtime loading of arbitrary scripts or plugins is prohibited.
- Each `ToolDefinition` declares:
  - `name: str` (unique, immutable identifier e.g. `evidence.scan_inventory`)
  - `version: str`
  - `description: str`
  - `input_model: type[BaseModel]` (Pydantic v2 with `extra='forbid'`)
  - `output_model: type[BaseModel]`
  - `required_permission: Permission`
  - `requires_case_access: bool = True`
  - `requires_evidence_reverify: bool = True`
  - `read_only_evidence: bool = True`
  - `timeout_seconds: int`
  - `requires_io_confirmation_if_model_proposed: bool`

### 2.3 `WorkflowOrchestrator`
- Executes registered, deterministic multi-step pipelines (`WorkflowDefinition`), where each step maps to a specific tool in `ToolRegistry` and passes typed `StepOutput` -> `StepInput`.
- Example Phase 2 deterministic workflow (`ingest_and_verify_case_evidence`):
  1. `evidence.enumerate_root` -> enumerates safe files inside registered root.
  2. `evidence.compute_initial_hashes` -> computes SHA-256 and records ledger entries.
  3. `evidence.verify_hashes` -> verifies hashes before marking inventory `VERIFIED`.
- No free-form LLM planning loop is permitted to invent arbitrary step sequences; Phase 3+ models may only propose known workflows or single approved read/analysis tools from `ToolRegistry`.

### 2.4 `TaskManager` (Execution, Pause, Resume, Cancel)
- Persists `investigation_tasks` and `task_steps` in PostgreSQL.
- **Bounded Concurrency:** Executes heavy deterministic steps on a dedicated worker pool (`max_workers = 2` or `3`, respecting Intel i5-13420H / 16 GB RAM limits) so UI requests remain responsive.
- **Cooperative Cancellation (`CancellationToken`):** Checked before every step and periodically inside chunked loops (e.g., every 10 MiB during SHA-256 hashing or every 5,000 rows during Pandas parsing).
- **Pause & Resume:**
  - `pause_task(task_id, actor)` sets a persistent pause signal; the worker finishes its current atomic chunk/step checkpoint, flushes `task_steps.checkpoint_json`, and transitions to `PAUSED`.
  - `resume_task(task_id, actor)` re-validates `actor`'s authorization on `case_id`, re-verifies SHA-256 of any target evidence files before continuing, and resumes from the next uncompleted step.

---

## 3. Execution Guardrails (Mandatory Pre-Dispatch Pipeline)

Before **any** tool executes (whether triggered directly by an IO button in Phase 1/2 or proposed by a future local model in Phase 3+):

1. **Session & Lock Check:** Session is active and not in 30-minute lock state.
2. **Role Check:** `actor.role == 'IO'` (`ADMIN` is unconditionally rejected).
3. **Case Isolation Check:** `actor` holds an active `case_assignments` entry for `case_id`.
4. **Tool Allowlist Check:** `tool_name` exists in `ToolRegistry` and is enabled.
5. **Argument Schema Check:** Input dict validates strictly against `tool.input_model` (`extra='forbid'`); any `evidence_file_id` values must belong to `case_id`.
6. **Evidence Integrity Check:** If the tool reads an evidence file, `EvidenceService.open_verified_readonly()` recomputes SHA-256 and aborts if modified.
7. **Audit Log:** `TASK_STEP_STARTED` and `TASK_STEP_COMPLETED` / `FAILED` recorded atomically.

---

## 4. Phase 1 vs Phase 2 vs Phase 3 Agent Capabilities

| Phase | Agent Capabilities Active | Model Dependency |
| :--- | :--- | :---: |
| **Phase 1** | `AgentController`, `TaskManager` (create, status, pause, resume, cancel), `ToolRegistry`, `audit` integration, deterministic system/inventory dry-run workflows. | **None (0%)** |
| **Phase 2** | Full Layer D deterministic tools registered in `ToolRegistry` (hashing, parsing, normalization, calculations, correlation, structured document generation). | **None (0%)** |
| **Phase 3+** | Optional natural-language router (`ModelProvider`) converts IO question into `ModelResponse.tool_proposals`, validated through the exact same Layer B/C guardrails and IO confirmation. | **Optional** |
