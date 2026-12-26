"""Case-scoped conversation service coordinating RBAC, agent controller, and audit."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import AgentExecutionContext, DeterministicAgentController
from app.audit import AuditEventInput, AuditService
from app.cases import CaseAuthorizationService
from app.chat.language import detect_message_language
from app.chat.repository import ChatMessageRepository
from app.database.chat_models import AgentExecutionModel, InvestigationMessageModel
from app.exceptions import ConflictAppError, NotFoundAppError
from app.schemas.chat import (
    AgentExecutionDTO,
    ChatSubmitResponse,
    ConversationDTO,
    MessageDTO,
    MessageSubmitRequest,
)
from app.security import ActorContext, AuthorizationService, Permission

_CONV_LOCK = threading.Lock()
_ACTIVE_EXEC_CANCEL: dict[str, threading.Event] = {}


class ConversationService:
    """Manages case-isolated investigation conversations without overwriting history."""

    def __init__(
        self,
        *,
        controller: DeterministicAgentController | None = None,
        repo: ChatMessageRepository | None = None,
        authz_service: AuthorizationService | None = None,
        case_authz: CaseAuthorizationService | None = None,
        audit_service: AuditService | None = None,
    ) -> None:
        self._audit = audit_service or AuditService()
        self._authz = authz_service or AuthorizationService(self._audit)
        self._case_authz = case_authz or CaseAuthorizationService(self._authz, self._audit)
        self._repo = repo or ChatMessageRepository()
        self._controller = controller or DeterministicAgentController(
            authz_service=self._authz,
            case_authz=self._case_authz,
            audit_service=self._audit,
        )

    @property
    def controller(self) -> DeterministicAgentController:
        return self._controller

    def create_conversation(
        self, session: Session, actor: ActorContext, *, case_id: str, title: str
    ) -> ConversationDTO:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_CHAT, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        conv_id = str(uuid.uuid4())
        dto = self._repo.create_conversation(
            session,
            conv_id=conv_id,
            case_id=case_row.id,
            user_id=actor.user_id,
            title=title.strip() or f"Investigation Chat — {case_row.crime_number}",
        )
        self._audit.record(
            session,
            AuditEventInput(
                event_type="CONVERSATION_CREATED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "conversation_id": conv_id},
            ),
        )
        session.commit()
        return dto

    def list_conversations(
        self, session: Session, actor: ActorContext, *, case_id: str
    ) -> list[ConversationDTO]:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_CHAT, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        return self._repo.list_conversations(session, case_id=case_row.id)

    def get_messages(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        conversation_id: str,
    ) -> list[MessageDTO]:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_CHAT, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)
        conv = self._repo.get_conversation(
            session, case_id=case_row.id, conversation_id=conversation_id
        )
        if conv is None:
            raise NotFoundAppError(
                error_code="CONVERSATION_NOT_FOUND",
                message="Authorized case conversation was not found.",
            )
        return self._repo.list_messages(
            session, case_id=case_row.id, conversation_id=conv.id
        )

    def submit_message(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        conversation_id: str,
        payload: MessageSubmitRequest,
    ) -> ChatSubmitResponse:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_CHAT, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        with _CONV_LOCK:
            conv = self._repo.get_conversation(
                session, case_id=case_row.id, conversation_id=conversation_id
            )
            if conv is None:
                raise NotFoundAppError(
                    error_code="CONVERSATION_NOT_FOUND",
                    message="Authorized case conversation was not found.",
                )

            if payload.idempotency_key:
                dup_user = self._repo.find_by_idempotency(
                    session,
                    case_id=case_row.id,
                    conversation_id=conv.id,
                    key=payload.idempotency_key,
                )
                if dup_user is not None:
                    # Do not re-run non-idempotent execution; return latest paired response.
                    if dup_user.original_text != payload.message_text:
                        raise ConflictAppError(
                            error_code="IDEMPOTENCY_KEY_REUSED",
                            message="Idempotency key already used for another message.",
                        )
                    all_msgs = self._repo.list_messages(
                        session, case_id=case_row.id, conversation_id=conv.id
                    )
                    dup_dto = self._repo.to_message_dto(dup_user)
                    agent_msg = next(
                        (
                            m
                            for m in all_msgs
                            if m.role == "AGENT" and m.created_at >= dup_dto.created_at
                        ),
                        None,
                    )
                    if agent_msg is None:
                        raise ConflictAppError(
                            error_code="DUPLICATE_MESSAGE_PENDING",
                            message="Duplicate message submission detected.",
                        )
                    return ChatSubmitResponse(
                        user_message=dup_dto,
                        agent_message=agent_msg,
                        response=None,
                    )

            detected_lang = detect_message_language(payload.message_text)
            now_user = datetime.now(UTC)
            user_msg = InvestigationMessageModel(
                id=str(uuid.uuid4()),
                conversation_id=conv.id,
                case_id=case_row.id,
                user_id=actor.user_id,
                role="INVESTIGATOR",
                original_text=payload.message_text,
                detected_language=detected_lang,
                processing_status="COMPLETED",
                response_type="INVESTIGATOR_QUERY",
                evidence_citations_json="[]",
                warnings_json="[]",
                idempotency_key=payload.idempotency_key,
                created_at=now_user,
            )
            session.add(user_msg)
            conv.message_count += 1
            conv.updated_at = now_user
            session.flush()

            self._audit.record(
                session,
                AuditEventInput(
                    event_type="MESSAGE_SUBMITTED",
                    result="SUCCESS",
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    metadata={
                        "case_id": case_row.id,
                        "conversation_id": conv.id,
                        "message_id": user_msg.id,
                        "language": detected_lang,
                        "has_requested_tool": bool(payload.requested_tool),
                    },
                ),
            )

            ctx = AgentExecutionContext(
                actor=actor,
                case_id=case_row.id,
                crime_number=case_row.crime_number,
                conversation_id=conv.id,
            )
            _ACTIVE_EXEC_CANCEL[ctx.execution_id] = ctx.cancel_event
            try:
                contract = self._controller.handle_request(
                    session,
                    ctx,
                    message_text=payload.message_text,
                    detected_language=detected_lang,
                    requested_tool=payload.requested_tool,
                    tool_arguments=payload.tool_arguments,
                )
            finally:
                _ACTIVE_EXEC_CANCEL.pop(ctx.execution_id, None)

            now_agent = datetime.now(UTC)
            agent_msg = InvestigationMessageModel(
                id=str(uuid.uuid4()),
                conversation_id=conv.id,
                case_id=case_row.id,
                user_id=actor.user_id,
                role="AGENT",
                original_text=contract.displayable_content,
                detected_language="en",
                processing_status=contract.status,
                agent_execution_id=ctx.execution_id,
                response_type=contract.response_type,
                structured_payload_json=(
                    json.dumps(contract.deterministic_data, default=str)
                    if contract.deterministic_data is not None
                    else None
                ),
                evidence_citations_json=json.dumps(
                    [c.model_dump() for c in contract.evidence_citations]
                ),
                warnings_json=json.dumps(contract.warnings),
                uncertainty_notes=(
                    "; ".join(contract.uncertainty_indicators)[:512]
                    if contract.uncertainty_indicators
                    else None
                ),
                model_metadata_json=(
                    json.dumps(contract.model_metadata) if contract.model_metadata else None
                ),
                created_at=now_agent,
            )
            session.add(agent_msg)
            conv.message_count += 1
            conv.updated_at = now_agent
            session.commit()

            return ChatSubmitResponse(
                user_message=self._repo.to_message_dto(user_msg),
                agent_message=self._repo.to_message_dto(agent_msg),
                response=contract,
            )

    def cancel_execution(
        self,
        session: Session,
        actor: ActorContext,
        *,
        case_id: str,
        execution_id: str,
    ) -> AgentExecutionDTO:
        self._authz.authorize(session, actor, Permission.INVESTIGATION_CHAT, case_id=case_id)
        case_row = self._case_authz.authorize_case_access(session, actor, case_id)

        exec_row = session.execute(
            select(AgentExecutionModel).where(
                AgentExecutionModel.id == execution_id,
                AgentExecutionModel.case_id == case_row.id,
            )
        ).scalar_one_or_none()
        if exec_row is None:
            raise NotFoundAppError(
                error_code="AGENT_EXECUTION_NOT_FOUND",
                message="Authorized agent execution was not found.",
            )
        if exec_row.status in {"COMPLETED", "FAILED", "CANCELLED"}:
            dto = self._repo.get_execution_dto(
                session, case_id=case_row.id, execution_id=exec_row.id
            )
            assert dto is not None
            return dto

        exec_row.cancel_requested = True
        ev = _ACTIVE_EXEC_CANCEL.get(execution_id)
        if ev is not None:
            ev.set()
        if exec_row.status in {"QUEUED", "RUNNING"} and ev is None:
            exec_row.status = "CANCELLED"
            exec_row.completed_at = datetime.now(UTC)

        self._audit.record(
            session,
            AuditEventInput(
                event_type="AGENT_TOOL_CANCELLED",
                result="SUCCESS",
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                metadata={"case_id": case_row.id, "execution_id": exec_row.id},
            ),
        )
        session.commit()
        dto = self._repo.get_execution_dto(session, case_id=case_row.id, execution_id=exec_row.id)
        assert dto is not None
        return dto
