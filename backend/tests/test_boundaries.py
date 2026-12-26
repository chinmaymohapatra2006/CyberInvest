"""Tests verifying Layer C (agent) and Layer F (model boundary) remain decoupled."""

from __future__ import annotations

from uuid import uuid4

from app.agent import TaskState
from app.models import ModelCapabilities, ModelMetadata, ModelRequest


def test_agent_and_model_boundaries_instantiate_without_llm_sdks() -> None:
    assert TaskState.PENDING.value == "PENDING"
    meta = ModelMetadata(
        model_id="test-meta-only",
        version="0.0.1",
        provider_type="none",
        weights_sha256="0" * 64,
        license_name="test",
    )
    caps = ModelCapabilities(
        max_context_tokens=4096,
        max_output_tokens=512,
        supports_structured_json=True,
        supports_tool_proposals=True,
        supports_streaming=False,
        supports_cancellation=True,
    )
    req = ModelRequest(
        request_id=uuid4(),
        case_id=uuid4(),
        task_id=uuid4(),
        system_instructions="System boundary test",
        user_query="Check schema",
    )
    assert meta.model_id == "test-meta-only"
    assert caps.supports_cancellation is True
    assert req.temperature == 0.0
