# Backend Structure (`backend/`)

The backend follows a modular monolith design with strict unidirectional dependencies and zero business logic in `app/main.py`.

## Directory & Module Responsibilities

| Module | Responsibility | Public Interface | Replacement Impact |
| :--- | :--- | :--- | :--- |
| `app/main.py` | App factory, lifespan, middleware, router & exception handler wiring | `create_app(settings=None) -> FastAPI` | Transport/ASGI entry only; services stay untouched |
| `app/config/settings.py` | Load & validate `development`/`test`/`production` settings | `AppSettings`, `load_settings()`, `ConfigurationError` | Secret source (e.g., DPAPI) can swap inside `load_settings` |
| `app/logging/logger.py` | Operational JSON/text logging with secret/sensitive redaction | `configure_logging()`, `get_logger()`, `sanitize_text()` | Sink/formatter swappable without changing callers |
| `app/exceptions/handlers.py` | Safe domain exceptions & global FastAPI handlers | `AppError` hierarchy, `register_exception_handlers()` | Error serialization isolated in one file |
| `app/middleware/request_context.py` | Correlation IDs, security headers, non-body HTTP timing logs | `RequestContextMiddleware` | Independent ASGI middleware |
| `app/database/engine.py` | SQLAlchemy pooling, `session_scope()`, parameterized connectivity check | `DatabaseManager`, `get_db_session()` | Repository/engine internals hidden from services |
| `app/services/health_service.py` | Separate process liveness from DB dependency readiness | `HealthService` | Testable with any `DatabaseManager` mock |
| `app/api/v1/health.py` | `/api/v1/health`, `/api/v1/health/live`, `/api/v1/health/ready` | FastAPI `APIRouter` | Thin HTTP adapter over `HealthService` |
| `app/agent/` | Layer C/D boundary protocols only (`TaskState`, `ToolRegistryProtocol`) | `app.agent` exports | Future implementation plugs behind protocols |
| `app/models/boundary.py` | Layer F provider-neutral `ModelProvider` contract (no SDKs) | `ModelProvider`, `ModelRequest`, `ModelResponse` | Model runtime adapters stay completely isolated |
