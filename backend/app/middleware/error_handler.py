from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import JSONResponse, Response

from app.core.exceptions import AppException, RateLimitError

logger = logging.getLogger("edubot.errors")


def build_error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "success": False,
            "error": {
                "code": code,
                "message": message,
                "request_id": request_id,
            },
        },
        headers=headers,
    )


class GlobalExceptionMiddleware(BaseHTTPMiddleware):
    """Layer 7: Catches unhandled errors and formats the unified JSON error envelope."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        req_id = getattr(request.state, "request_id", "-")
        try:
            return await call_next(request)
        except AppException as exc:
            headers = {"Retry-After": str(exc.retry_after)} if isinstance(exc, RateLimitError) else None
            return build_error_response(
                status_code=exc.status_code,
                code=exc.code,
                message=exc.message,
                request_id=req_id,
                headers=headers,
            )
        except Exception:
            logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
            return build_error_response(
                status_code=500,
                code="INTERNAL_SERVER_ERROR",
                message="Đã xảy ra lỗi hệ thống nội bộ. Vui lòng thử lại sau.",
                request_id=req_id,
            )


def register_exception_handlers(app: FastAPI) -> None:
    """Register FastAPI-level exception handlers matching the unified error format."""

    @app.exception_handler(AppException)
    async def handle_app_exception(request: Request, exc: AppException) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "-")
        headers = {"Retry-After": str(exc.retry_after)} if isinstance(exc, RateLimitError) else None
        return build_error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            request_id=req_id,
            headers=headers,
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "-")
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            422: "VALIDATION_ERROR",
            429: "RATE_LIMIT_EXCEEDED",
        }
        detail = exc.detail if isinstance(exc.detail, str) else "Yêu cầu không hợp lệ."
        return build_error_response(
            status_code=exc.status_code,
            code=code_map.get(exc.status_code, f"HTTP_{exc.status_code}"),
            message=detail,
            request_id=req_id,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        req_id = getattr(request.state, "request_id", "-")
        errors = exc.errors()
        if errors:
            first = errors[0]
            loc = ".".join(str(part) for part in first.get("loc", []) if part != "body")
            msg = f"Dữ liệu không hợp lệ tại '{loc}': {first.get('msg', '')}" if loc else str(first.get("msg", "Dữ liệu không hợp lệ."))
        else:
            msg = "Dữ liệu đầu vào không hợp lệ."
        return build_error_response(
            status_code=422,
            code="VALIDATION_ERROR",
            message=msg,
            request_id=req_id,
        )
