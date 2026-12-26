"""Centralized domain exceptions and safe HTTP error responses.

Purpose:
    Maps internal exceptions and framework validation errors to stable,
    non-sensitive ErrorResponse payloads without exposing stack traces, SQL,
    paths, or configuration secrets.

Public Interface:
    - AppError hierarchy
    - register_exception_handlers(app) -> None
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.logging import get_logger
from app.schemas.common import ErrorResponse

_logger = get_logger("exceptions")


class AppError(Exception):
    """Base domain exception with stable error code and safe public message."""

    def __init__(
        self,
        error_code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.status_code = status_code


class ValidationAppError(AppError):
    """Raised on semantic validation failures."""

    def __init__(self, message: str = "Invalid request input.") -> None:
        super().__init__(
            error_code="VALIDATION_ERROR",
            message=message,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )


class DatabaseConnectivityError(AppError):
    """Raised when a required database operation cannot reach PostgreSQL."""

    def __init__(self, message: str = "Database dependency is unavailable.") -> None:
        super().__init__(
            error_code="DATABASE_UNAVAILABLE",
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class ServiceUnavailableError(AppError):
    """Raised when a backend dependency is not ready."""

    def __init__(self, message: str = "Service is temporarily unavailable.") -> None:
        super().__init__(
            error_code="SERVICE_UNAVAILABLE",
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class AuthenticationAppError(AppError):
    """Raised on failed, missing, or expired authentication."""

    def __init__(
        self,
        error_code: str = "AUTHENTICATION_FAILED",
        message: str = "Authentication failed.",
    ) -> None:
        super().__init__(
            error_code=error_code,
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )


class SessionLockedAppError(AppError):
    """Raised when an authenticated session is locked due to inactivity."""

    def __init__(
        self,
        message: str = "Session is locked due to inactivity. Re-enter password to unlock.",
    ) -> None:
        super().__init__(
            error_code="SESSION_LOCKED",
            message=message,
            status_code=status.HTTP_423_LOCKED,
        )


class AuthorizationAppError(AppError):
    """Raised when an authenticated actor lacks required permission."""

    def __init__(
        self,
        error_code: str = "FORBIDDEN",
        message: str = "You do not have permission to perform this operation.",
    ) -> None:
        super().__init__(
            error_code=error_code,
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
        )


class NotFoundAppError(AppError):
    """Raised when a requested or authorized resource is not found."""

    def __init__(
        self,
        error_code: str = "NOT_FOUND",
        message: str = "The requested resource was not found.",
    ) -> None:
        super().__init__(
            error_code=error_code,
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
        )


class ConflictAppError(AppError):
    """Raised on uniqueness or state-conflict errors (e.g., duplicate bootstrap)."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(
            error_code=error_code,
            message=message,
            status_code=status.HTTP_409_CONFLICT,
        )


class RateLimitAppError(AppError):
    """Raised when login or unlock attempts exceed rate limits."""

    def __init__(
        self, message: str = "Too many authentication attempts. Please wait and retry."
    ) -> None:
        super().__init__(
            error_code="RATE_LIMITED",
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )


class NotImplementedAppError(AppError):
    """Raised for authorized routes whose downstream domain module is not yet built."""

    def __init__(self, message: str = "This feature is not implemented yet.") -> None:
        super().__init__(
            error_code="NOT_IMPLEMENTED",
            message=message,
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
        )


def _get_correlation_id(request: Request) -> str | None:
    return getattr(request.state, "correlation_id", None)


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global safe exception handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        corr_id = _get_correlation_id(request)
        _logger.warning(
            "Domain error handled: %s",
            exc.error_code,
            extra={"correlation_id": corr_id, "context": {"status_code": exc.status_code}},
        )
        body = ErrorResponse(
            error_code=exc.error_code,
            message=exc.message,
            correlation_id=corr_id,
        )
        return JSONResponse(status_code=exc.status_code, content=body.model_dump())

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        corr_id = _get_correlation_id(request)
        _logger.warning(
            "Request validation failed",
            extra={"correlation_id": corr_id, "context": {"error_count": len(exc.errors())}},
        )
        body = ErrorResponse(
            error_code="REQUEST_VALIDATION_ERROR",
            message="The request payload or parameters failed validation.",
            correlation_id=corr_id,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=body.model_dump(),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        corr_id = _get_correlation_id(request)
        code = "NOT_FOUND" if exc.status_code == 404 else f"HTTP_{exc.status_code}"
        safe_msg = (
            "The requested resource was not found."
            if exc.status_code == 404
            else "The request could not be completed."
        )
        body = ErrorResponse(
            error_code=code,
            message=safe_msg,
            correlation_id=corr_id,
        )
        return JSONResponse(status_code=exc.status_code, content=body.model_dump())

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        corr_id = _get_correlation_id(request)
        # Log exception type only; keep raw messages, bodies, and secrets off logs & responses.
        _logger.error(
            "Unhandled internal exception (%s)",
            type(exc).__name__,
            extra={"correlation_id": corr_id},
        )
        body = ErrorResponse(
            error_code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred. Reference the correlation ID.",
            correlation_id=corr_id,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(),
        )
