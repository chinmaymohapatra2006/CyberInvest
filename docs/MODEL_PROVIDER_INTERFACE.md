# Future Model Provider Interface (`MODEL_PROVIDER_INTERFACE.md`)

The Layer F interface in `backend/app/models/boundary.py` and `backend/app/models/registry.py` keeps the agent controller independent of vendor SDKs:

- **Contracts**: `ModelProvider` (`get_metadata()`, `get_capabilities()`, `health_check()`, `generate(ModelRequest) -> ModelResponse`, `cancel(request_id)`), `ModelRequest`, `ModelResponse`, `ModelMetadata`, `ModelCapabilities`, `ModelHealthStatus`, `ContextItem`, `ToolDescriptor`, and `ToolProposal`.
- **Typed Errors**: `ModelUnavailableError`, `ModelTimeoutError`, `ModelCancelledError`, `ModelSchemaValidationError`, and `ModelContextLimitError`.
- **Default Phase 1 Behavior (`UnconfiguredModelProvider`)**: Returns `UNAVAILABLE` on health check and raises `ModelUnavailableError` on `generate()`. No external inference API, weights, or fake AI production responses exist.
- **Test-Only Adapters**: Isolated strictly inside test suites (`_TestOnlyFakeModelAdapter` in `backend/tests/test_chat_isolation_and_security.py`) and never registered in production startup.
