"""Minimal FastAPI application entry point.

Responsibilities (strictly limited):
    - Load validated configuration.
    - Configure structured redacting logger.
    - Initialize DatabaseManager lifecycle.
    - Register CORS and RequestContext middleware.
    - Register centralized exception handlers.
    - Mount versioned API routers.

No business logic belongs in this module.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import api_v1_router
from app.config import AppEnvironment, AppSettings, load_settings
from app.database import DatabaseManager
from app.exceptions import register_exception_handlers
from app.logging import configure_logging, get_logger
from app.middleware import RequestContextMiddleware


def create_app(settings: AppSettings | None = None) -> FastAPI:
    """Build and wire the CyberInvest AI FastAPI application instance."""
    resolved_settings = settings or load_settings()
    configure_logging(
        level=resolved_settings.log_level,
        log_format=resolved_settings.log_format.value,
    )
    logger = get_logger("startup")

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        db_manager = DatabaseManager(resolved_settings)
        application.state.settings = resolved_settings
        application.state.db_manager = db_manager
        if db_manager.is_configured:
            try:
                from sqlalchemy import inspect as sa_inspect

                from app.analysis import AnalysisJobManager
                from app.evidence import ScanTaskManager
                from app.ocr import OcrJobManager
                from app.parsing import ProcessingJobManager

                with db_manager.session_scope() as boot_session:
                    table_names = sa_inspect(boot_session.get_bind()).get_table_names()
                    if "evidence_scan_tasks" in table_names:
                        recovered = ScanTaskManager.recover_interrupted_scans(boot_session)
                        if recovered:
                            logger.warning(
                                "Recovered interrupted evidence scan tasks",
                                extra={"context": {"recovered_count": recovered}},
                            )
                    if "evidence_processing_jobs" in table_names:
                        recovered_jobs = ProcessingJobManager.recover_interrupted_jobs(
                            boot_session
                        )
                        if recovered_jobs:
                            logger.warning(
                                "Recovered interrupted processing jobs",
                                extra={"context": {"recovered_count": recovered_jobs}},
                            )
                    if "ocr_jobs" in table_names:
                        recovered_ocr = OcrJobManager.recover_interrupted_jobs(boot_session)
                        if recovered_ocr:
                            logger.warning(
                                "Recovered interrupted OCR jobs",
                                extra={"context": {"recovered_count": recovered_ocr}},
                            )
                    if "analysis_jobs" in table_names:
                        recovered_analysis = AnalysisJobManager.recover_interrupted_jobs(
                            boot_session
                        )
                        if recovered_analysis:
                            logger.warning(
                                "Recovered interrupted analysis jobs",
                                extra={"context": {"recovered_count": recovered_analysis}},
                            )
            except Exception as exc:
                logger.warning(
                    "Scan recovery skipped during startup (%s)",
                    type(exc).__name__,
                )
        logger.info(
            "CyberInvest AI backend initialized",
            extra={
                "context": {
                    "env": resolved_settings.env.value,
                    "version": resolved_settings.app_version,
                    "db_configured": db_manager.is_configured,
                }
            },
        )
        try:
            yield
        finally:
            db_manager.dispose()
            logger.info("CyberInvest AI backend shutdown complete")

    docs_url = None if resolved_settings.env == AppEnvironment.PRODUCTION else "/docs"
    redoc_url = None if resolved_settings.env == AppEnvironment.PRODUCTION else "/redoc"

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        docs_url=docs_url,
        redoc_url=redoc_url,
        lifespan=lifespan,
    )

    # Pre-bind state for direct ASGI calls where lifespan may not have run.
    application.state.settings = resolved_settings
    application.state.db_manager = DatabaseManager(resolved_settings)

    application.add_middleware(RequestContextMiddleware)
    if resolved_settings.allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(resolved_settings.allowed_origins),
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "X-Correlation-ID", "X-CSRF-Token"],
        )

    register_exception_handlers(application)
    application.include_router(api_v1_router)
    return application


app = create_app()
