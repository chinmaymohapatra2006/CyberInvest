# Deterministic Agent Controller (`AGENT_CONTROLLER.md`)

`DeterministicAgentController` (`backend/app/agent/controller.py`) orchestrates investigation requests deterministically inside one authorized case:

1. **Identity & Case Scope**: Verifies `Permission.INVESTIGATION_CHAT` (`ADMIN` denied `403`) and active case access via `CaseAuthorizationService` (`404` anti-IDOR for unauthorized IO users).
2. **Execution Context**: Creates a single `AgentExecutionContext` holding `execution_id`, `case_id`, `crime_number`, `conversation_id`, timeout budget, and cooperative `threading.Event` cancel flag, persisted in `agent_executions`.
3. **Workflow Dispatch**:
   - Explicit `requested_tool` or deterministic command trigger (`/case`, `/evidence`, `/processing`, `/counts`, `/ocr`, `/citations`) executes cleanly through `ToolExecutionService`.
   - Open-ended natural-language queries (English, Tamil, mixed Tamil-English) inspect `ModelAdapterRegistry.get_active_provider()`. With `UnconfiguredModelProvider` active, the controller returns `status="MODEL_UNAVAILABLE"`, `response_type="CAPABILITY_NOTICE"` honestly without inventing AI answers.
4. **Cancellation & Auditing**: Records `AGENT_EXECUTION_STARTED`, `AGENT_TOOL_SELECTED`, `AGENT_TOOL_COMPLETED`, `AGENT_TOOL_FAILED`, `AGENT_TOOL_CANCELLED`, `AGENT_CITATIONS_RETURNED`, and `MODEL_AVAILABILITY_CHECKED` without logging sensitive message text or evidence payloads.
