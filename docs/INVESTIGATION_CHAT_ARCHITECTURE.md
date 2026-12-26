# Investigation Chat & Agent Architecture (Prompt 8)

## Strict Architectural Separation
1. **Layer A — Investigation Chat UI** (`frontend/src/features/chat/CaseChatPage.tsx`): Renders active case metadata, saved conversations, messages with timestamps, deterministic result panels, warnings, and evidence citation tables. Never executes backend tools or database queries directly; inaccessible to `ADMIN` users.
2. **Layer B/C — Chat Storage & Deterministic Agent Orchestration** (`backend/app/chat/`, `backend/app/agent/`): Independently manages case-scoped conversations, message persistence, RBAC/case authorization, deterministic workflow dispatch, schema-validated tool execution, provenance citations, and audit logging.
3. **Layer F — Future Model Integration Boundary** (`backend/app/models/`): Provider-neutral adapter boundary (`ModelProvider`, `ModelAdapterRegistry`, `UnconfiguredModelProvider`, `ModelProposalSecurityValidator`) with zero real model SDKs, external APIs, or fake AI answers.

## Module Map
- Chat persistence & coordination: `backend/app/database/chat_models.py`, `backend/app/chat/language.py`, `backend/app/chat/repository.py`, `backend/app/chat/service.py`
- Agent orchestration & tools: `backend/app/agent/context.py`, `permissions.py`, `citations.py`, `response_contract.py`, `registry.py`, `tools.py`, `executor.py`, `controller.py`
- Model boundary & security: `backend/app/models/boundary.py`, `registry.py`, `security_boundary.py`
- FastAPI endpoints: `backend/app/api/v1/chat.py`, `backend/app/schemas/chat.py`
- Migration: `backend/alembic/versions/0007_chat_and_agent.py`
