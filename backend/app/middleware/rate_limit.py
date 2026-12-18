from __future__ import annotations

import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.security import decode_token


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Layer 4: Redis Sliding Window rate limiter keyed by IP and authenticated user_id."""

    WINDOW_SECONDS = 60

    def _resolve_bucket(self, path: str) -> tuple[str, int]:
        limits = get_settings().system.rate_limits
        if path.startswith("/api/v1/auth/login") or path.startswith("/api/v1/auth/register"):
            return "auth", limits.auth_attempts_per_min
        if path.startswith("/api/v1/ota/check"):
            return "ota_check", limits.ota_checks_per_min
        return "api", limits.api_requests_per_min

    def _extract_subject(self, request: Request) -> str:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            raw_token = auth_header[7:].strip()
            if raw_token:
                try:
                    payload = decode_token(raw_token)
                    sub = payload.get("sub")
                    if sub:
                        return f"uid:{sub}"
                except Exception:
                    pass
        forwarded_for = request.headers.get("X-Forwarded-For")
        if forwarded_for:
            client_ip = forwarded_for.split(",")[0].strip()
        elif request.client and request.client.host:
            client_ip = request.client.host
        else:
            client_ip = "unknown"
        return f"ip:{client_ip}"

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if request.method == "OPTIONS" or path in ("/api/v1/system/health", "/docs", "/openapi.json", "/redoc"):
            return await call_next(request)

        bucket, max_requests = self._resolve_bucket(path)
        subject = self._extract_subject(request)
        redis_key = f"rl:{bucket}:{subject}"

        now = time.time()
        window_start = now - self.WINDOW_SECONDS
        redis = get_redis()

        await redis.zremrangebyscore(redis_key, 0, window_start)
        current_count = await redis.zcard(redis_key)

        if current_count >= max_requests:
            oldest = await redis.zrange(redis_key, 0, 0, withscores=True)
            retry_after = self.WINDOW_SECONDS
            if oldest:
                retry_after = max(1, int(self.WINDOW_SECONDS - (now - float(oldest[0][1]))))
            req_id = getattr(request.state, "request_id", "-")
            return JSONResponse(
                status_code=429,
                content={
                    "success": False,
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": "Bạn đã gửi quá nhiều yêu cầu, vui lòng thử lại sau ít giây.",
                        "request_id": req_id,
                    },
                },
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(max_requests),
                    "X-RateLimit-Remaining": "0",
                },
            )

        member = f"{now:.6f}:{uuid.uuid4().hex[:8]}"
        await redis.zadd(redis_key, {member: now})
        await redis.expire(redis_key, self.WINDOW_SECONDS + 5)

        remaining = max(0, max_requests - (current_count + 1))
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
