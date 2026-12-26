"""Reusable SQLAlchemy database engine, pooling, and connectivity verification.

Purpose:
    Centralizes all database engine creation, session lifecycle management, and
    safe parameterized connectivity checks so no module duplicates DB wiring.

Public Interface:
    - DatabaseManager(settings)
    - DatabaseManager.session_scope() -> ContextManager[Session]
    - DatabaseManager.check_connectivity() -> DatabaseConnectivityResult
    - DatabaseManager.dispose() -> None
    - get_db_session(request) -> Iterator[Session]

Security Controls:
    - Uses parameterized SQLAlchemy queries exclusively.
    - Never returns connection strings, credentials, or raw driver tracebacks.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Literal

from fastapi import Request
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import AppSettings
from app.exceptions import DatabaseConnectivityError
from app.logging import get_logger

_logger = get_logger("database")


@dataclass(frozen=True)
class DatabaseConnectivityResult:
    """Safe, non-sensitive summary of database connectivity status."""

    status: Literal["connected", "unavailable", "not_configured", "disabled"]
    detail: str


class DatabaseManager:
    """Manages SQLAlchemy Engine, pooled sessions, and safe connectivity checks."""

    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None

        dsn = settings.resolved_database_url()
        if dsn is not None:
            engine_kwargs: dict[str, object] = {"pool_pre_ping": True, "future": True}
            if dsn.startswith("sqlite"):
                # SQLite in-memory/test connections do not use QueuePool overflow args.
                engine_kwargs["connect_args"] = {"check_same_thread": False}
            else:
                engine_kwargs["pool_size"] = settings.db_pool_size
                engine_kwargs["max_overflow"] = settings.db_max_overflow
                engine_kwargs["connect_args"] = {"connect_timeout": 3}
            self._engine = create_engine(dsn, **engine_kwargs)
            self._session_factory = sessionmaker(
                bind=self._engine,
                autocommit=False,
                autoflush=False,
                expire_on_commit=False,
            )

    @property
    def is_configured(self) -> bool:
        """Return True when an engine and session factory are initialized."""
        return self._engine is not None and self._session_factory is not None

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """Yield a transactional SQLAlchemy Session with automatic rollback on error."""
        if self._session_factory is None:
            raise DatabaseConnectivityError("Database is not configured or disabled.")

        session = self._session_factory()
        try:
            yield session
            session.commit()
        except SQLAlchemyError as exc:
            session.rollback()
            _logger.error(
                "Database session error (%s)",
                type(exc).__name__,
            )
            raise DatabaseConnectivityError("Database operation failed.") from exc
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def check_connectivity(self) -> DatabaseConnectivityResult:
        """Execute a parameterized SELECT 1 check without exposing DSN details."""
        if not self._settings.db_enabled:
            return DatabaseConnectivityResult(
                status="disabled",
                detail="Database connectivity is disabled by configuration.",
            )
        if self._engine is None:
            return DatabaseConnectivityResult(
                status="not_configured",
                detail="Database credentials or URL are not configured.",
            )

        try:
            with self._engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return DatabaseConnectivityResult(
                status="connected",
                detail="Database connection verified.",
            )
        except SQLAlchemyError as exc:
            _logger.warning(
                "Database connectivity check failed (%s)",
                type(exc).__name__,
            )
            return DatabaseConnectivityResult(
                status="unavailable",
                detail="Database server is unreachable or rejected connection.",
            )

    def dispose(self) -> None:
        """Dispose pooled connections cleanly on application shutdown."""
        if self._engine is not None:
            self._engine.dispose()


def get_db_session(request: Request) -> Iterator[Session]:
    """FastAPI dependency yielding a scoped DB session from app.state.db_manager."""
    db_manager: DatabaseManager = request.app.state.db_manager
    with db_manager.session_scope() as session:
        yield session
