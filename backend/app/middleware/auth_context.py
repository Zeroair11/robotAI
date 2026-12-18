from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from app.core.security import decode_token


class AuthContextMiddleware(BaseHTTPMiddleware):
    """Layer 5: Extracts authenticated user context from Bearer JWT into request.state."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request.state.user_id = None
        request.state.role = None
        request.state.token_type = None
        request.state.auth_error = None

        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            raw_token = auth_header[7:].strip()
            if raw_token:
                try:
                    payload = decode_token(raw_token)
                    request.state.user_id = payload.get("sub")
                    request.state.role = payload.get("role")
                    request.state.token_type = payload.get("type")
                except Exception as exc:
                    request.state.auth_error = str(exc)

        return await call_next(request)
