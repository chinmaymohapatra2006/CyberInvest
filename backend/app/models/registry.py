"""Model adapter registry and unconfigured default provider (no real LLM in Prompt 8)."""

from __future__ import annotations

from uuid import UUID

from app.models.boundary import (
    ModelCapabilities,
    ModelHealthStatus,
    ModelMetadata,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelUnavailableError,
)


class UnconfiguredModelProvider:
    """Honest default adapter when no local pretrained model is installed/enabled."""

    def get_metadata(self) -> ModelMetadata:
        return ModelMetadata(
            model_id="unconfigured",
            version="0.0.0",
            provider_type="none",
            weights_sha256="0" * 64,
            license_name="N/A",
        )

    def get_capabilities(self) -> ModelCapabilities:
        return ModelCapabilities(
            max_context_tokens=1,
            max_output_tokens=1,
            supports_structured_json=False,
            supports_tool_proposals=False,
            supports_streaming=False,
            supports_cancellation=False,
            supported_languages=(),
        )

    def health_check(self) -> ModelHealthStatus:
        return ModelHealthStatus(
            status="UNAVAILABLE",
            model_id=None,
            memory_usage_mb=None,
            detail=(
                "No local AI language model is configured. Deterministic investigation "
                "workflows and approved tools remain operational."
            ),
        )

    def generate(self, request: ModelRequest) -> ModelResponse:
        raise ModelUnavailableError(
            "MODEL_NOT_CONFIGURED",
            "Natural-language model assistance is unavailable because no AI model is configured.",
            retryable=False,
        )

    def cancel(self, request_id: UUID) -> bool:
        return False


class ModelAdapterRegistry:
    """Registry managing optional local model adapters behind the ModelProvider contract."""

    def __init__(self, *, active_provider: ModelProvider | None = None) -> None:
        self._adapters: dict[str, ModelProvider] = {}
        self._active_name: str | None = None
        if active_provider is not None:
            meta = active_provider.get_metadata()
            self._adapters[meta.model_id] = active_provider
            self._active_name = meta.model_id

    def register_adapter(self, adapter: ModelProvider, *, activate: bool = False) -> None:
        meta = adapter.get_metadata()
        self._adapters[meta.model_id] = adapter
        if activate:
            self._active_name = meta.model_id

    def get_active_provider(self) -> ModelProvider:
        if self._active_name and self._active_name in self._adapters:
            return self._adapters[self._active_name]
        return UnconfiguredModelProvider()

    def is_model_configured(self) -> bool:
        health = self.get_active_provider().health_check()
        return health.status == "READY"
