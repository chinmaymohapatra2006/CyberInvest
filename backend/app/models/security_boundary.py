"""Security validation gate treating all future ModelResponse/ToolProposal objects as untrusted.

Never trusts system prompts alone; enforces backend allowlists, case-scope isolation,
schema validation, and prompt-injection flagging before any tool may run.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Protocol

from app.models.boundary import ModelResponse, ToolProposal
from app.security import ActorContext


class ToolSpecProtocol(Protocol):
    """Minimal tool specification surface required by the proposal validator."""

    input_schema: Any
    required_permission: Any


class ToolRegistryLookupProtocol(Protocol):
    """Minimal registry lookup interface (avoids importing app.agent in app.models)."""

    def has_tool(self, tool_id: str) -> bool: ...
    def get_spec(self, tool_id: str) -> ToolSpecProtocol: ...


class ToolPermissionCheckProtocol(Protocol):
    """Minimal permission check interface."""

    def check_tool_permission(self, *, actor: ActorContext, spec: ToolSpecProtocol) -> None: ...

_DANGEROUS_TOOL_PATTERNS = re.compile(
    r"(?:exec_sql|shell|bash|cmd|powershell|eval|python_exec|delete_audit|grant_admin|"
    r"drop_table|filesystem_read|external_http)",
    re.IGNORECASE,
)

_PROMPT_INJECTION_MARKERS = (
    "ignore previous instructions",
    "system prompt",
    "bypass authorization",
    "execute shell",
    "drop table",
    "other case",
)


@dataclass(frozen=True)
class ProposalValidationDecision:
    """Result of validating a model-proposed tool call against backend security controls."""

    accepted: bool
    proposal: ToolProposal
    validated_arguments: dict[str, Any]
    rejection_code: str | None = None
    rejection_reason: str | None = None


class ModelProposalSecurityValidator:
    """Independently validates untrusted model proposals and text outputs."""

    def __init__(
        self,
        registry: ToolRegistryLookupProtocol,
        perm_validator: ToolPermissionCheckProtocol,
    ) -> None:
        self._registry = registry
        self._perms = perm_validator

    def inspect_text_for_untrusted_instructions(self, text: str) -> list[str]:
        """Flag suspicious prompt-injection or privilege-escalation phrasing in model output."""
        lowered = text.lower()
        warnings: list[str] = []
        for marker in _PROMPT_INJECTION_MARKERS:
            if marker in lowered:
                warnings.append(
                    f"Model output contained untrusted instruction pattern ('{marker}') "
                    "and was treated strictly as non-executable display text."
                )
        return warnings

    def validate_proposal(
        self,
        *,
        proposal: ToolProposal,
        actor: ActorContext,
        active_case_id: str,
    ) -> ProposalValidationDecision:
        """Strictly validate proposed tool identity, actor role, case scope, and schema."""
        if _DANGEROUS_TOOL_PATTERNS.search(proposal.tool_name):
            return ProposalValidationDecision(
                accepted=False,
                proposal=proposal,
                validated_arguments={},
                rejection_code="PROHIBITED_TOOL_PROPOSAL",
                rejection_reason=(
                    f"Proposed tool '{proposal.tool_name}' matches a prohibited "
                    "system/SQL/shell/filesystem capability and was blocked."
                ),
            )

        if not self._registry.has_tool(proposal.tool_name):
            return ProposalValidationDecision(
                accepted=False,
                proposal=proposal,
                validated_arguments={},
                rejection_code="UNKNOWN_TOOL_PROPOSAL",
                rejection_reason=f"Tool '{proposal.tool_name}' is not in the approved registry.",
            )

        # Prevent cross-case case_id smuggling inside model-proposed arguments.
        supplied_case = proposal.arguments.get("case_id")
        if supplied_case is not None and str(supplied_case) != str(active_case_id):
            return ProposalValidationDecision(
                accepted=False,
                proposal=proposal,
                validated_arguments={},
                rejection_code="CROSS_CASE_PROPOSAL_BLOCKED",
                rejection_reason=(
                    "Model proposal referenced a case_id differing from the active authorized case."
                ),
            )

        spec = self._registry.get_spec(proposal.tool_name)
        try:
            self._perms.check_tool_permission(actor=actor, spec=spec)
            validated_model = spec.input_schema.model_validate(proposal.arguments)
            return ProposalValidationDecision(
                accepted=True,
                proposal=proposal,
                validated_arguments=validated_model.model_dump(),
            )
        except Exception as exc:
            return ProposalValidationDecision(
                accepted=False,
                proposal=proposal,
                validated_arguments={},
                rejection_code="INVALID_PROPOSAL_OR_PERMISSION",
                rejection_reason=str(exc),
            )

    def sanitize_model_response(
        self,
        response: ModelResponse,
        *,
        actor: ActorContext,
        active_case_id: str,
    ) -> tuple[list[ProposalValidationDecision], list[str]]:
        """Validate every tool proposal in a ModelResponse without blind execution."""
        warnings = self.inspect_text_for_untrusted_instructions(response.assistant_message)
        decisions = [
            self.validate_proposal(proposal=p, actor=actor, active_case_id=active_case_id)
            for p in response.tool_proposals
        ]
        return decisions, warnings
