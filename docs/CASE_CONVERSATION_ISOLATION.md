# Case-Scoped Conversation & Memory Isolation (`CASE_CONVERSATION_ISOLATION.md`)

- **Database Boundary**: `investigation_conversations`, `agent_executions`, and `investigation_messages` carry `case_id` and composite foreign keys (`(conversation_id, case_id)` -> `investigation_conversations(id, case_id)` and `(agent_execution_id, case_id)` -> `agent_executions(id, case_id)`).
- **Backend Route Enforcement**: Every route validates `Permission.INVESTIGATION_CHAT` (`ADMIN` denied `403`) and `CaseAuthorizationService.authorize_case_access` (uniform `404` for unauthorized IO users). Both `case_id` and `conversation_id` must match in the same row.
- **No Global Cross-Case Memory**: There is zero cross-case retrieval, search, or shared conversation cache.
- **Exact Language & History Preservation**: Messages are append-only (`idempotency_key` deduplicates retries cleanly); Tamil, English, and mixed Tamil-English Unicode inputs (`ta`, `en`, `ta-en`) are stored verbatim without translating identifiers or altering message text.
- **UI Isolation**: `CaseChatPage.tsx` clears `conversations`, `activeConvId`, `messages`, and `caseDetail` immediately when `caseId` changes.
