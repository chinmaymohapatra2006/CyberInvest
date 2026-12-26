# Investigation Chat, Agent & Model Boundary Testing (`CHAT_TESTING.md`)

## Backend Unit Tests (`backend/tests/test_chat_and_agent_units.py` & `test_boundaries.py`)
- **Language Detection (`detect_message_language`)**: Verifies English (`en`), Tamil (`ta`), mixed Tamil-English (`ta-en`), and numeric-only (`unknown`) detection while preserving identifiers untouched.
- **Evidence Citations (`EvidenceCitationService`)**: Verifies complete SHA-256 + filename provenance passes, missing SHA-256/IDs are flagged `provenance_verified=False` (`unsupported_reason`), mismatched case citations are filtered, and OCR citations retain `PROCESSED EXTRACT (OCR)` + confidence + review warnings.
- **Tool Allowlist & Proposal Security (`ModelProposalSecurityValidator`)**: Confirms 7 approved tools are registered, blocks prohibited SQL/shell/filesystem proposals (`PROHIBITED_TOOL_PROPOSAL`), blocks unknown dynamic tools (`UNKNOWN_TOOL_PROPOSAL`), blocks cross-case `case_id` smuggling (`CROSS_CASE_PROPOSAL_BLOCKED`), enforces `ADMIN` denial, and flags untrusted instructions inside model text.
- **Unconfigured Model, Timeout & Cancel**: Confirms `UnconfiguredModelProvider` returns `UNAVAILABLE` and raises `ModelUnavailableError`; confirms slow tool execution fails with `TOOL_TIMEOUT` and pre-cancelled execution returns `CANCELLED`.

## Backend Integration, Auth & Case Isolation Tests (`backend/tests/test_chat_isolation_and_security.py`)
- **Authentication & RBAC**: Verifies `401` when unauthenticated or session expired, `423` when inactivity-locked, `403` for `ADMIN` across `/models/status`, `/agent/tools`, and `/cases/{id}/chat/*`, and `200`/`201` for authorized `IO`.
- **Cross-Case Isolation**: Two IO accounts across separate cases verify `404` anti-IDOR on cases and conversation IDs, plus DB-level composite FK `IntegrityError` when inserting cross-case `InvestigationMessageModel`.
- **Tool Execution, Idempotency & Language Preservation**: Executes `evidence.list` with verified SHA-256 citations, confirms `idempotency_key` deduplicates retries, rejects unknown tools (`UNSUPPORTED`) and invalid args (`FAILED`), preserves mixed Tamil-English queries verbatim (`MODEL_UNAVAILABLE` / `CAPABILITY_NOTICE` when no model is configured), and verifies conversation history restoration.
- **Test-Only Adapter Boundary**: Exercises `_TestOnlyFakeModelAdapter` (strictly test-only) across valid tool proposal (`case.summary`), malicious SQL + prompt-injection proposal blocking, `ModelTimeoutError` handling, and execution cancellation.
- **Audit Redaction**: Confirms `CONVERSATION_CREATED`, `MESSAGE_SUBMITTED`, `AGENT_EXECUTION_STARTED`, `AGENT_TOOL_SELECTED`, `AGENT_TOOL_COMPLETED`, `AGENT_CITATIONS_RETURNED`, `AGENT_TOOL_REJECTED`, and `MODEL_AVAILABILITY_CHECKED` emit without sensitive message text or phone numbers.

## Frontend Tests (`frontend/src/tests/Chat.test.tsx`)
Verifies `CaseChatPage` displays model availability notice, renders deterministic tool controls, restores saved history, submits Tamil/English queries, renders structured payloads and verified evidence citation badges, and resets case state on route switches.
