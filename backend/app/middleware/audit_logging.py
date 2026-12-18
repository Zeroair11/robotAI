from __future__ import annotations

import logging
import time

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("edubot.audit")


class AuditAndLatencyMiddleware(BaseHTTPMiddleware):
    """Layer 6: Measures request latency in milliseconds and emits structured audit logs."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        response.headers["X-Process-Time-Ms"] = str(elapsed_ms)

        user_id = getattr(request.state, "user_id", None) or "anonymous"
        role = getattr(request.state, "role", None) or "-"
        client_ip = request.client.host if request.client else "unknown"
        logger.info(
            "HTTP %s %s -> %s (%.2fms) user=%s role=%s ip=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            user_id,
            role,
            client_ip,
        )
        return response
