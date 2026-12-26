"""Bounded deterministic tool executor enforcing permissions, schemas, timeouts & citations."""

from __future__ import annotations

import threading
import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.agent.citations import EvidenceCitationService
from app.agent.context import AgentExecutionContext
from app.agent.permissions import ToolPermissionValidator
from app.agent.registry import ControlledToolRegistry, ToolExecutionError, UnknownToolError
from app.agent.response_contract import (
    AgentErrorPayload,
    AgentResponseContract,
    ToolExecutionReference,
)
from app.audit import AuditEventInput, AuditService
from app.exceptions import AuthorizationAppError, NotFoundAppError


class ToolExecutionService:
    """Executes only registered deterministic tools inside strict authorization & timeout bounds."""

    def __init__(
        self,
        registry: ControlledToolRegistry,
        *,
        perm_validator: ToolPermissionValidator | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._registry = registry
        self._perms = perm_validator or ToolPermissionValidator()
        self._audit = audit_service or AuditService()

    def execute_tool(
        self,
        session: Session,
        ctx: AgentExecutionContext,
        *,
        tool_id: str,
        raw_params: dict[str, Any],
    ) -> AgentResponseContract:
        """Validate tool, permissions, case isolation, and inputs before executing."""
        response_id = str(uuid.uuid4())
        try:
            spec = self._registry.get_spec(tool_id)
        except UnknownToolError:
            self._record_audit(
                session,
                ctx,
                event_type="AGENT_TOOL_REJECTED",
                result="DENIED",
                tool_id=tool_id,
                extra={"reason": "unknown_tool"},
            )
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="UNSUPPORTED",
                response_type="UNSUPPORTED_REQUEST",
                is_deterministic_only=True,
                displayable_content=(
                    f"Tool '{tool_id}' is not registered in the approved tool allowlist."
                ),
                error=AgentErrorPayload(
                    error_code="UNKNOWN_TOOL",
                    message=f"Tool '{tool_id}' is not approved for execution.",
                ),
            )

        if ctx.is_cancelled():
            return self._cancelled_response(ctx, response_id, spec.tool_id, spec.version)

        supplied_case = raw_params.get("case_id")
        try:
            crime_number = self._perms.authorize_tool_execution(
                session,
                actor=ctx.actor,
                case_id=ctx.case_id,
                spec=spec,
                supplied_case_id=str(supplied_case) if supplied_case is not None else None,
            )
        except (AuthorizationAppError, NotFoundAppError) as exc:
            self._record_audit(
                session,
                ctx,
                event_type="AGENT_TOOL_REJECTED",
                result="DENIED",
                tool_id=spec.tool_id,
                extra={"reason": "permission_or_case_denied"},
            )
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="FAILED",
                response_type="ERROR",
                is_deterministic_only=True,
                displayable_content=exc.message,
                error=AgentErrorPayload(error_code=exc.error_code, message=exc.message),
            )

        # Strip optional matching case_id before schema validation unless schema includes it
        clean_params = dict(raw_params)
        clean_params.pop("case_id", None)
        try:
            validated_input = spec.input_schema.model_validate(clean_params)
        except ValidationError as exc:
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="FAILED",
                response_type="ERROR",
                is_deterministic_only=True,
                displayable_content="Invalid arguments supplied for deterministic tool.",
                error=AgentErrorPayload(
                    error_code="INVALID_TOOL_ARGUMENTS",
                    message=str(exc.errors()[0].get("msg", "Invalid arguments")),
                ),
            )

        self._record_audit(
            session,
            ctx,
            event_type="AGENT_TOOL_SELECTED",
            result="SUCCESS",
            tool_id=spec.tool_id,
            extra={"tool_version": spec.version},
        )

        # Execute with bounded wall-clock timeout guard using worker thread when timeout < 60s.
        result_holder: list[Any] = []
        error_holder: list[BaseException] = []

        # Note: SQLAlchemy Session isn't thread-safe across arbitrary threads when shared;
        # execute directly if same-thread DB session is required, while checking timeout & cancel.
        ctx.timeout_seconds = spec.timeout_seconds
        try:
            if ctx.is_cancelled():
                return self._cancelled_response(ctx, response_id, spec.tool_id, spec.version)

            # Enforce explicit execution timeout cleanly using timer flag + handler check.
            timeout_timer = threading.Timer(spec.timeout_seconds, ctx.cancel_event.set)
            timeout_timer.daemon = True
            timed_out_flag = threading.Event()
            orig_set = timeout_timer.function

            def _mark_timeout() -> None:
                timed_out_flag.set()
                ctx.cancel_event.set()

            timeout_timer.function = _mark_timeout
            del orig_set
            timeout_timer.start()
            try:
                handler_out = spec.handler(session, ctx, validated_input)
                result_holder.append(handler_out)
            finally:
                timeout_timer.cancel()

            if timed_out_flag.is_set() or ctx.is_timed_out():
                raise ToolExecutionError(
                    "TOOL_TIMEOUT",
                    f"Tool '{spec.tool_id}' exceeded timeout ({spec.timeout_seconds}s).",
                )
            if ctx.is_cancelled():
                return self._cancelled_response(ctx, response_id, spec.tool_id, spec.version)
        except ToolExecutionError as exc:
            error_holder.append(exc)
            self._record_audit(
                session,
                ctx,
                event_type="AGENT_TOOL_FAILED",
                result="FAILURE",
                tool_id=spec.tool_id,
                extra={"error_code": exc.error_code},
            )
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="FAILED",
                response_type="ERROR",
                is_deterministic_only=True,
                displayable_content=str(exc),
                tool_execution_ref=ToolExecutionReference(
                    execution_id=ctx.execution_id,
                    tool_id=spec.tool_id,
                    tool_version=spec.version,
                    duration_ms=ctx.elapsed_ms(),
                ),
                error=AgentErrorPayload(error_code=exc.error_code, message=str(exc)),
            )
        except Exception as exc:
            self._record_audit(
                session,
                ctx,
                event_type="AGENT_TOOL_FAILED",
                result="FAILURE",
                tool_id=spec.tool_id,
                extra={"error_type": type(exc).__name__},
            )
            return AgentResponseContract(
                response_id=response_id,
                case_id=ctx.case_id,
                conversation_id=ctx.conversation_id,
                execution_id=ctx.execution_id,
                status="FAILED",
                response_type="ERROR",
                is_deterministic_only=True,
                displayable_content="Deterministic tool execution failed safely.",
                tool_execution_ref=ToolExecutionReference(
                    execution_id=ctx.execution_id,
                    tool_id=spec.tool_id,
                    tool_version=spec.version,
                    duration_ms=ctx.elapsed_ms(),
                ),
                error=AgentErrorPayload(
                    error_code="TOOL_EXECUTION_ERROR",
                    message=f"Tool failed safely ({type(exc).__name__}).",
                ),
            )

        out = result_holder[0]
        validated_output = spec.output_schema.model_validate(out.structured_data)
        safe_cits, cit_warnings = EvidenceCitationService.filter_for_case(
            out.citations, crime_number
        )
        all_warnings = list(dict.fromkeys([*out.warnings, *cit_warnings]))
        uncertainty = [w for w in all_warnings if "OCR" in w or "Unsupported" in w]

        self._record_audit(
            session,
            ctx,
            event_type="AGENT_TOOL_COMPLETED",
            result="SUCCESS",
            tool_id=spec.tool_id,
            extra={"duration_ms": ctx.elapsed_ms(), "citation_count": len(safe_cits)},
        )
        if safe_cits:
            self._record_audit(
                session,
                ctx,
                event_type="AGENT_CITATIONS_RETURNED",
                result="SUCCESS",
                tool_id=spec.tool_id,
                extra={"citation_count": len(safe_cits)},
            )

        return AgentResponseContract(
            response_id=response_id,
            case_id=ctx.case_id,
            conversation_id=ctx.conversation_id,
            execution_id=ctx.execution_id,
            status="COMPLETED",
            response_type="DETERMINISTIC_RESULT",
            is_deterministic_only=True,
            displayable_content=out.summary_text,
            deterministic_data=validated_output.model_dump(),
            evidence_citations=safe_cits,
            tool_execution_ref=ToolExecutionReference(
                execution_id=ctx.execution_id,
                tool_id=spec.tool_id,
                tool_version=spec.version,
                duration_ms=ctx.elapsed_ms(),
            ),
            warnings=all_warnings,
            uncertainty_indicators=uncertainty,
        )

    def _cancelled_response(
        self, ctx: AgentExecutionContext, response_id: str, tool_id: str, version: str
    ) -> AgentResponseContract:
        return AgentResponseContract(
            response_id=response_id,
            case_id=ctx.case_id,
            conversation_id=ctx.conversation_id,
            execution_id=ctx.execution_id,
            status="CANCELLED",
            response_type="CAPABILITY_NOTICE",
            is_deterministic_only=True,
            displayable_content=f"Execution of tool '{tool_id}' was cancelled.",
            tool_execution_ref=ToolExecutionReference(
                execution_id=ctx.execution_id,
                tool_id=tool_id,
                tool_version=version,
                duration_ms=ctx.elapsed_ms(),
            ),
        )

    def _record_audit(
        self,
        session: Session,
        ctx: AgentExecutionContext,
        *,
        event_type: str,
        result: str,
        tool_id: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        meta: dict[str, Any] = {
            "case_id": ctx.case_id,
            "conversation_id": ctx.conversation_id,
            "execution_id": ctx.execution_id,
            "tool_id": tool_id,
        }
        if extra:
            meta.update(extra)
        self._audit.record(
            session,
            AuditEventInput(
                event_type=event_type,  # type: ignore[arg-type]
                result=result,  # type: ignore[arg-type]
                actor_id=ctx.actor.user_id,
                actor_role=ctx.actor.role.value,
                metadata=meta,
            ),
        )
