# Model Security Boundary (`MODEL_SECURITY_BOUNDARY.md`)

`ModelProposalSecurityValidator` (`backend/app/models/security_boundary.py`) treats every `ModelResponse` and `ToolProposal` from a future model as untrusted input:

1. **Prohibited Capability Pattern Blocking**: Blocks tool names matching SQL, shell, bash, PowerShell, eval, filesystem read, audit deletion, or external HTTP patterns (`PROHIBITED_TOOL_PROPOSAL`).
2. **Allowlist Gate**: Rejects any tool absent from `ControlledToolRegistry` (`UNKNOWN_TOOL_PROPOSAL`).
3. **Case-Scope Enforcement**: Rejects any proposal whose `arguments.case_id` differs from the active authorized case (`CROSS_CASE_PROPOSAL_BLOCKED`).
4. **Role & Schema Enforcement**: Invokes `ToolPermissionValidator.check_tool_permission` and Pydantic `extra="forbid"` input validation before any proposed tool can execute.
5. **Prompt-Injection Neutralization**: Flags common instruction-override substrings inside `assistant_message` and treats model text strictly as non-executable display data separated from `deterministic_data` (`is_deterministic_only=False`).
6. **Admin Exclusion**: Admins receive `403` on `/api/v1/models/status`, `/api/v1/agent/tools`, and `/api/v1/cases/{case_id}/chat/*`.
