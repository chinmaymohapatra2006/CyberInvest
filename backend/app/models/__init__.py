"""Future model integration boundary package (Layer F).

No model SDKs, weights, external AI APIs, or fake AI responses exist here.
"""

from app.models.boundary import (
    ModelCancelledError,
    ModelCapabilities,
    ModelContextLimitError,
    ModelError,
    ModelHealthStatus,
    ModelMetadata,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelSchemaValidationError,
    ModelTimeoutError,
    ModelUnavailableError,
    ToolDescriptor,
    ToolProposal,
)
from app.models.registry import ModelAdapterRegistry, UnconfiguredModelProvider
from app.models.security_boundary import (
    ModelProposalSecurityValidator,
    ProposalValidationDecision,
)

__all__ = [
    "ModelAdapterRegistry",
    "ModelCancelledError",
    "ModelCapabilities",
    "ModelContextLimitError",
    "ModelError",
    "ModelHealthStatus",
    "ModelMetadata",
    "ModelProposalSecurityValidator",
    "ModelProvider",
    "ModelRequest",
    "ModelResponse",
    "ModelSchemaValidationError",
    "ModelTimeoutError",
    "ModelUnavailableError",
    "ProposalValidationDecision",
    "ToolDescriptor",
    "ToolProposal",
    "UnconfiguredModelProvider",
]
