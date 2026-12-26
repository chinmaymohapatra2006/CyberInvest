"""Centralized exception hierarchy and safe FastAPI handlers."""

from app.exceptions.handlers import (
    AppError,
    AuthenticationAppError,
    AuthorizationAppError,
    ConflictAppError,
    DatabaseConnectivityError,
    NotFoundAppError,
    NotImplementedAppError,
    RateLimitAppError,
    ServiceUnavailableError,
    SessionLockedAppError,
    ValidationAppError,
    register_exception_handlers,
)

__all__ = [
    "AppError",
    "AuthenticationAppError",
    "AuthorizationAppError",
    "ConflictAppError",
    "DatabaseConnectivityError",
    "NotFoundAppError",
    "NotImplementedAppError",
    "RateLimitAppError",
    "ServiceUnavailableError",
    "SessionLockedAppError",
    "ValidationAppError",
    "register_exception_handlers",
]
