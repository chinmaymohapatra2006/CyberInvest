"""Deterministic Agent Controller orchestrating workflows, tools & optional model boundary."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.agent.context import AgentExecutionContext
from app.agent.executor import ToolExecutionService
from app.agent.permissions import ToolPermissionValidator
from app.agent.registry import ControlledToolRegistry
from app.agent.response_contract import (
    AgentErrorPayload,
    AgentResponseContract,
    ToolExecutionReference,
)
from app.agent.tools import build_default_tool_registry
from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.database.chat_models import AgentExecutionModel
from app.models import (
    ModelAdapterRegistry,
    ModelCancelledError,
    ModelError,
    ModelProposalSecurityValidator,
    ModelRequest,
    ModelSchemaValidationError,
    ModelTimeoutError,
    ModelUnavailableError,
    ToolDescriptor,
)
from app.security import AuthorizationService, Permission

_DETERMINISTIC_COMMAND_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("/case", "case summary", "case status", "case info"), "case.summary"),
    (("/evidence", "list evidence", "evidence files", "evidence inventory"), "evidence.list"),
    (("/jobs", "/processing", "processing status", "parsing status"), "processing.jobs"),
    (("/counts", "parsed counts", "record counts", "cdr counts"), "parsing.counts"),
    (("/ocr", "ocr status", "ocr progress", "scanned status"), "ocr.status"),
    (
        ("/citations", "/references", "evidence references", "evidence citations"),
        "evidence.citations",
    ),
    (
        ("/completeness", "case completeness"),
        "guidance.completeness",
    ),
    (
        ("/gaps", "what information is missing", "missing evidence", "evidence gaps"),
        "guidance.gaps",
    ),
    (
        ("/quality", "which records need review", "data quality"),
        "guidance.data_quality",
    ),
    (
        ("/recommendations", "what should i verify next", "next steps"),
        "guidance.recommendations",
    ),
    (
        ("/inconsistencies", "record inconsistencies", "contradictions"),
        "guidance.inconsistencies",
    ),
)


class DeterministicAgentController:
    """Case-scoped, permission-enforced agent controller independent of LLM SDKs."""

    def __init__(
        self,
        *,
        registry: ControlledToolRegistry | None = None,
        model_registry: ModelAdapterRegistry | None = None,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._registry = registry or build_default_tool_registry()
        self._model_registry = model_registry or ModelAdapterRegistry()
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)
        self._perm_validator = ToolPermissionValidator(self._authz, self._case_authz)
        self._executor = ToolExecutionService(
            self._registry,
            perm_validator=self._perm_validator,
            audit_service=self._audit,
        )
        self._proposal_validator = ModelProposalSecurityValidator(
            self._registry, self._perm_validator
        )

    @property
    def tool_registry(self) -> ControlledToolRegistry:
        return self._registry

    @property
    def model_registry(self) -> ModelAdapterRegistry:
        return self._model_registry

    def handle_request(
        self,
        session: Session,
        ctx: AgentExecutionContext,
        *,
        message_text: str,
        detected_language: str,
        requested_tool: str | None = None,
        tool_arguments: dict[str, Any] | None = None,
    ) -> AgentResponseContract:
        """Orchestrate one case-scoped agent execution cleanly and record audit/DB state."""
        self._authz.authorize(
            session, ctx.actor, Permission.INVESTIGATION_CHAT, case_id=ctx.case_id
        )
        self._case_authz.authorize_case_access(session, ctx.actor, ctx.case_id)

        cleaned_tool = requested_tool.strip() if requested_tool else ""
        resolved_tool = cleaned_tool or None
        if resolved_tool is None:
            resolved_tool = self._match_deterministic_command(message_text)

        req_cat = "DETERMINISTIC_TOOL" if resolved_tool else "NATURAL_LANGUAGE_QUERY"
        wf_name = f"tool:{resolved_tool}" if resolved_tool else "model_boundary_check"

        exec_row = AgentExecutionModel(
            id=ctx.execution_id,
            case_id=ctx.case_id,
            conversation_id=ctx.conversation_id,
            initiated_by_id=ctx.actor.user_id,
            request_category=req_cat,
            workflow_name=wf_name,
            status="RUNNING",
            selected_tool_id=resolved_tool,
            validated_params_json=json.dumps(tool_arguments or {}, sort_keys=True, default=str),
            response_type="PENDING",
            created_at=datetime.now(UTC),
        )
        session.add(exec_row)
        session.flush()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="AGENT_EXECUTION_STARTED",
                result="SUCCESS",
                actor_id=ctx.actor.user_id,
                actor_role=ctx.actor.role.value,
                metadata={
                    "case_id": ctx.case_id,
                    "conversation_id": ctx.conversation_id,
                    "execution_id": ctx.execution_id,
                    "request_category": req_cat,
                    "language": detected_language,
                },
            ),
        )

        if resolved_tool is not None:
            resp = self._executor.execute_tool(
                session,
                ctx,
                tool_id=resolved_tool,
                raw_params=tool_arguments or {},
            )
            if self._registry.has_tool(resolved_tool):
                exec_row.tool_version = self._registry.get_spec(resolved_tool).version
        else:
            resp = self._handle_natural_language(
                session,
                ctx,
                message_text=message_text,
                detected_language=detected_language,
                exec_row=exec_row,
            )

        exec_row.status = (
            "CANCELLED"
            if resp.status == "CANCELLED"
            else ("FAILED" if resp.status in {"FAILED", "UNSUPPORTED"} else "COMPLETED")
        )
        exec_row.response_type = resp.response_type
        exec_row.duration_ms = ctx.elapsed_ms()
        if resp.error:
            exec_row.error_code = resp.error.error_code
            exec_row.error_message = resp.error.message[:512]
        exec_row.completed_at = datetime.now(UTC)
        session.flush()
        return resp

    def _match_deterministic_command(self, text: str) -> str | None:
        cleaned = " ".join(text.strip().lower().split())
        for triggers, tool_id in _DETERMINISTIC_COMMAND_MAP:
            if any(cleaned == t or cleaned.startswith(t + " ") for t in triggers):
                return tool_id
        return None

    def _handle_natural_language(
        self,
        session: Session,
        ctx: AgentExecutionContext,
        *,
        message_text: str,
        detected_language: str,
        exec_row: AgentExecutionModel,
    ) -> AgentResponseContract:
        provider = self._model_registry.get_active_provider()
        health = provider.health_check()

        self._audit.record(
            session,
            AuditEventInput(
                event_type="MODEL_AVAILABILITY_CHECKED",
                result="SUCCESS",
                actor_id=ctx.actor.user_id,
                actor_role=ctx.actor.role.value,
                metadata={
                    "case_id": ctx.case_id,
                    "execution_id": ctx.execution_id,
                    "model_status": health.status,
                    "model_id": health.model_id,
                },
            ),
        )

        response_id = str(uuid.uuid4())
        if health.status != "READY":
            tool_names = ", ".join(s.tool_id for s in self._registry.list_specs())
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="MODEL_UNAVAILABLE",
                response_type="CAPABILITY_NOTICE",
                is_deterministic_only=True,
                displayable_content=(
                    "Natural-language AI model assistance is unavailable because no local model "
                    "is configured in this phase. Your message has been preserved verbatim in case "
                    f"history (language: {detected_language}). You can invoke deterministic tools "
                    f"directly using quick actions or commands: {tool_names}."
                ),
                warnings=[health.detail],
                uncertainty_indicators=[
                    "Open-ended Tamil/English NLP interpretation awaits Prompt 9+ local model."
                ],
                model_metadata={
                    "status": health.status,
                    "model_id": health.model_id,
                },
            )

        # Future / test-adapter invocation path with strict untrusted proposal validation.
        descriptors = [
            ToolDescriptor(
                name=s.tool_id,
                description=s.description,
                parameters_json_schema=s.input_schema.model_json_schema(),
            )
            for s in self._registry.list_specs()
        ]
        try:
            req = ModelRequest(
                request_id=uuid.uuid4(),
                case_id=uuid.UUID(ctx.case_id),
                task_id=uuid.UUID(ctx.execution_id),
                conversation_id=uuid.UUID(ctx.conversation_id),
                language_hint=detected_language,
                system_instructions=(
                    "Assist Investigating Officer strictly within active case scope. "
                    "Never invent evidence or execute unsafe operations."
                ),
                user_query=message_text,
                available_tools=descriptors,
            )
            model_resp = provider.generate(req)
        except ModelCancelledError as exc:
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="CANCELLED",
                response_type="CAPABILITY_NOTICE",
                is_deterministic_only=True,
                displayable_content="Model generation was cancelled.",
                error=AgentErrorPayload(error_code=exc.error_code, message=str(exc)),
            )
        except ModelTimeoutError as exc:
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="FAILED",
                response_type="ERROR",
                is_deterministic_only=True,
                displayable_content="Model provider timed out safely.",
                error=AgentErrorPayload(error_code=exc.error_code, message=str(exc)),
            )
        except (ModelSchemaValidationError, ModelUnavailableError, ModelError) as exc:
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="FAILED",
                response_type="ERROR",
                is_deterministic_only=True,
                displayable_content=f"Model boundary error: {exc}",
                error=AgentErrorPayload(error_code=exc.error_code, message=str(exc)),
            )

        decisions, sec_warnings = self._proposal_validator.sanitize_model_response(
            model_resp, actor=ctx.actor, active_case_id=ctx.case_id
        )
        all_warnings = list(sec_warnings)
        deterministic_payload: dict[str, Any] | None = None
        citations = []
        tool_ref: ToolExecutionReference | None = None

        for dec in decisions:
            if not dec.accepted:
                all_warnings.append(
                    f"Blocked untrusted model tool proposal '{dec.proposal.tool_name}': "
                    f"{dec.rejection_reason}"
                )
                continue
            exec_row.selected_tool_id = dec.proposal.tool_name
            tool_out = self._executor.execute_tool(
                session,
                ctx,
                tool_id=dec.proposal.tool_name,
                raw_params=dec.validated_arguments,
            )
            deterministic_payload = tool_out.deterministic_data
            citations.extend(tool_out.evidence_citations)
            tool_ref = tool_out.tool_execution_ref
            all_warnings.extend(tool_out.warnings)
            break

        return AgentResponseContract(
            response_id=response_id,
            case_id=ctx.case_id,
            conversation_id=ctx.conversation_id,
            execution_id=ctx.execution_id,
            status="COMPLETED",
            response_type="DETERMINISTIC_RESULT" if tool_ref else "CAPABILITY_NOTICE",
            is_deterministic_only=False,
            displayable_content=model_resp.assistant_message,
            deterministic_data=deterministic_payload,
            evidence_citations=citations,
            tool_execution_ref=tool_ref,
            warnings=list(dict.fromkeys(all_warnings)),
            uncertainty_indicators=[
                "Assistant text originated from a model adapter and is separated from "
                "deterministic tool outputs."
            ],
            model_metadata=model_resp.model_metadata.model_dump(),
        )
