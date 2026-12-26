"""FastAPI routes for Investigation Chat, Tool Registry, Model Status & Execution Cancel."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_permission
from app.chat import ConversationService
from app.database import get_db_session
from app.schemas.chat import (
    AgentExecutionDTO,
    ChatSubmitResponse,
    ConversationCreateRequest,
    ConversationDTO,
    MessageDTO,
    MessageSubmitRequest,
    ModelStatusResponse,
    RegisteredToolDescriptorDTO,
)
from app.security import ActorContext, Permission

router = APIRouter(tags=["investigation-chat"])


def _get_conversation_service(request: Request) -> ConversationService:
    svc = getattr(request.app.state, "conversation_service", None)
    if svc is None:
        svc = ConversationService()
        request.app.state.conversation_service = svc
    return svc


@router.get("/models/status", response_model=ModelStatusResponse)
def get_model_status(
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> ModelStatusResponse:
    del actor
    provider = svc.controller.model_registry.get_active_provider()
    health = provider.health_check()
    meta = provider.get_metadata()
    caps = provider.get_capabilities()
    return ModelStatusResponse(
        status=health.status,
        model_id=health.model_id,
        version=meta.version,
        provider_type=meta.provider_type,
        detail=health.detail,
        supports_tool_proposals=caps.supports_tool_proposals,
        supported_languages=list(caps.supported_languages),
    )


@router.get("/agent/tools", response_model=list[RegisteredToolDescriptorDTO])
def list_approved_tools(
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> list[RegisteredToolDescriptorDTO]:
    del actor
    return [
        RegisteredToolDescriptorDTO(
            tool_id=spec.tool_id,
            name=spec.name,
            version=spec.version,
            description=spec.description,
            required_permission=spec.required_permission.value,
            requires_case_access=spec.requires_case_access,
            timeout_seconds=spec.timeout_seconds,
            input_schema=spec.input_schema.model_json_schema(),
        )
        for spec in svc.controller.tool_registry.list_specs()
    ]


@router.post(
    "/cases/{case_id}/chat/conversations",
    response_model=ConversationDTO,
    status_code=201,
)
def create_conversation(
    case_id: str,
    payload: ConversationCreateRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> ConversationDTO:
    return svc.create_conversation(db, actor, case_id=case_id, title=payload.title)


@router.get("/cases/{case_id}/chat/conversations", response_model=list[ConversationDTO])
def list_conversations(
    case_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> list[ConversationDTO]:
    return svc.list_conversations(db, actor, case_id=case_id)


@router.get(
    "/cases/{case_id}/chat/conversations/{conversation_id}/messages",
    response_model=list[MessageDTO],
)
def list_conversation_messages(
    case_id: str,
    conversation_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> list[MessageDTO]:
    return svc.get_messages(db, actor, case_id=case_id, conversation_id=conversation_id)


@router.post(
    "/cases/{case_id}/chat/conversations/{conversation_id}/messages",
    response_model=ChatSubmitResponse,
    status_code=201,
)
def submit_conversation_message(
    case_id: str,
    conversation_id: str,
    payload: MessageSubmitRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> ChatSubmitResponse:
    return svc.submit_message(
        db, actor, case_id=case_id, conversation_id=conversation_id, payload=payload
    )


@router.post(
    "/cases/{case_id}/chat/executions/{execution_id}/cancel",
    response_model=AgentExecutionDTO,
)
def cancel_agent_execution(
    case_id: str,
    execution_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.INVESTIGATION_CHAT)),
    svc: ConversationService = Depends(_get_conversation_service),
) -> AgentExecutionDTO:
    return svc.cancel_execution(db, actor, case_id=case_id, execution_id=execution_id)
