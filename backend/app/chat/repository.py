"""Append-only, strictly case-scoped repository for conversations & investigation messages."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from sqlalchemy import asc, desc, select
from sqlalchemy.orm import Session

from app.agent.citations import EvidenceCitation
from app.database.chat_models import (
    AgentExecutionModel,
    InvestigationConversationModel,
    InvestigationMessageModel,
)
from app.schemas.chat import (
    AgentExecutionDTO,
    ConversationDTO,
    MessageDTO,
)


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _as_utc_opt(dt: datetime | None) -> datetime | None:
    return _as_utc(dt) if dt is not None else None


class ChatMessageRepository:
    """Data-access layer strictly scoping conversations, messages, and executions by case_id."""

    def create_conversation(
        self,
        session: Session,
        *,
        conv_id: str,
        case_id: str,
        user_id: str,
        title: str,
    ) -> ConversationDTO:
        now = datetime.now(UTC)
        row = InvestigationConversationModel(
            id=conv_id,
            case_id=case_id,
            created_by_id=user_id,
            title=title[:200],
            message_count=0,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
        session.flush()
        return self._to_conv_dto(row)

    def get_conversation(
        self, session: Session, *, case_id: str, conversation_id: str
    ) -> InvestigationConversationModel | None:
        return session.execute(
            select(InvestigationConversationModel).where(
                InvestigationConversationModel.id == conversation_id,
                InvestigationConversationModel.case_id == case_id,
            )
        ).scalar_one_or_none()

    def list_conversations(
        self, session: Session, *, case_id: str, limit: int = 50
    ) -> list[ConversationDTO]:
        rows = (
            session.execute(
                select(InvestigationConversationModel)
                .where(InvestigationConversationModel.case_id == case_id)
                .order_by(desc(InvestigationConversationModel.updated_at))
                .limit(limit)
            )
            .scalars()
            .all()
        )
        return [self._to_conv_dto(r) for r in rows]

    def find_by_idempotency(
        self, session: Session, *, case_id: str, conversation_id: str, key: str
    ) -> InvestigationMessageModel | None:
        return session.execute(
            select(InvestigationMessageModel).where(
                InvestigationMessageModel.case_id == case_id,
                InvestigationMessageModel.conversation_id == conversation_id,
                InvestigationMessageModel.idempotency_key == key,
            )
        ).scalar_one_or_none()

    def list_messages(
        self, session: Session, *, case_id: str, conversation_id: str
    ) -> list[MessageDTO]:
        rows = (
            session.execute(
                select(InvestigationMessageModel)
                .where(
                    InvestigationMessageModel.case_id == case_id,
                    InvestigationMessageModel.conversation_id == conversation_id,
                )
                .order_by(asc(InvestigationMessageModel.created_at))
            )
            .scalars()
            .all()
        )
        return [self.to_message_dto(r) for r in rows]

    def get_execution_dto(
        self, session: Session, *, case_id: str, execution_id: str
    ) -> AgentExecutionDTO | None:
        row = session.execute(
            select(AgentExecutionModel).where(
                AgentExecutionModel.id == execution_id,
                AgentExecutionModel.case_id == case_id,
            )
        ).scalar_one_or_none()
        if row is None:
            return None
        return AgentExecutionDTO(
            id=row.id,
            case_id=row.case_id,
            conversation_id=row.conversation_id,
            initiated_by_id=row.initiated_by_id,
            request_category=row.request_category,
            workflow_name=row.workflow_name,
            status=row.status,  # type: ignore[arg-type]
            selected_tool_id=row.selected_tool_id,
            tool_version=row.tool_version,
            response_type=row.response_type,
            duration_ms=row.duration_ms,
            error_code=row.error_code,
            error_message=row.error_message,
            cancel_requested=row.cancel_requested,
            created_at=_as_utc(row.created_at),
            completed_at=_as_utc_opt(row.completed_at),
        )

    @staticmethod
    def to_message_dto(row: InvestigationMessageModel) -> MessageDTO:
        cits_raw = json.loads(row.evidence_citations_json)
        return MessageDTO(
            id=row.id,
            conversation_id=row.conversation_id,
            case_id=row.case_id,
            user_id=row.user_id,
            role=row.role,  # type: ignore[arg-type]
            original_text=row.original_text,
            detected_language=row.detected_language,
            processing_status=row.processing_status,  # type: ignore[arg-type]
            agent_execution_id=row.agent_execution_id,
            response_type=row.response_type,
            structured_payload=(
                json.loads(row.structured_payload_json) if row.structured_payload_json else None
            ),
            evidence_citations=[EvidenceCitation.model_validate(c) for c in cits_raw],
            warnings=json.loads(row.warnings_json),
            uncertainty_notes=row.uncertainty_notes,
            model_metadata=(
                json.loads(row.model_metadata_json) if row.model_metadata_json else None
            ),
            created_at=_as_utc(row.created_at),
        )

    @staticmethod
    def _to_conv_dto(row: InvestigationConversationModel) -> ConversationDTO:
        return ConversationDTO(
            id=row.id,
            case_id=row.case_id,
            created_by_id=row.created_by_id,
            title=row.title,
            message_count=row.message_count,
            created_at=_as_utc(row.created_at),
            updated_at=_as_utc(row.updated_at),
        )
