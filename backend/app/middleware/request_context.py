"""Request correlation, security headers, and safe metadata logging middleware.

Purpose:
    Assigns a correlation ID per request, adds baseline defensive HTTP headers,
    and logs method/path/status/duration without reading or logging request bodies.
"""

from __future__ import annotations

import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.logging import get_logger

_logger = get_logger("http")
_CORR_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attaches correlation ID, defensive HTTP headers, and safe request logs."""

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        incoming_corr = request.headers.get("X-Correlation-ID", "").strip()
        correlation_id = (
            incoming_corr if _CORR_ID_RE.match(incoming_corr) else uuid.uuid4().hex
        )
        request.state.correlation_id = correlation_id

        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)

        response.headers["X-Correlation-ID"] = correlation_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"

        _logger.info(
            "HTTP request completed",
            extra={
                "correlation_id": correlation_id,
                "context": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            },
        )
        return response
