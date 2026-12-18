from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_middleware_stack_order_headers_and_error_envelope(test_env: dict) -> None:
    app = test_env["app"]
    client = test_env["client"]

    # Verify exact Starlette middleware order (outermost to innermost: 1..7)
    mw_names = [m.cls.__name__ for m in app.user_middleware]
    assert mw_names == [
        "RequestIDMiddleware",
        "CORSMiddleware",
        "SecurityHeadersMiddleware",
        "RateLimitMiddleware",
        "AuthContextMiddleware",
        "AuditAndLatencyMiddleware",
        "GlobalExceptionMiddleware",
    ]

    # Verify security headers, RequestID propagation, and latency header
    resp = await client.get("/api/v1/system/public-config", headers={"X-Request-ID": "trace-phase2-001"})
    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "trace-phase2-001"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert "X-Process-Time-Ms" in resp.headers
    assert resp.headers["X-RateLimit-Limit"] == "120"

    # Verify unified error JSON format on unauthorized call
    unauth = await client.get("/api/v1/auth/me", headers={"X-Request-ID": "trace-err-401"})
    assert unauth.status_code == 401
    err = unauth.json()
    assert err["success"] is False
    assert err["error"]["code"] == "UNAUTHORIZED"
    assert err["error"]["request_id"] == "trace-err-401"


@pytest.mark.asyncio
async def test_rate_limit_middleware_blocks_after_threshold(test_env: dict) -> None:
    client = test_env["client"]
    settings = test_env["settings"]
    limit = settings.system.rate_limits.auth_attempts_per_min
    assert limit == 10

    # Send exactly `limit` failed login attempts -> all return 401
    for i in range(limit):
        r = await client.post(
            "/api/v1/auth/login",
            json={"email": f"nobody{i}@example.com", "password": "wrongpassword"},
        )
        assert r.status_code == 401, f"Attempt {i + 1} unexpected status {r.status_code}"

    # The (limit + 1)th attempt must be blocked by RateLimitMiddleware with 429
    blocked = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "wrongpassword"},
    )
    assert blocked.status_code == 429
    body = blocked.json()
    assert body["success"] is False
    assert body["error"]["code"] == "RATE_LIMIT_EXCEEDED"
    assert body["error"]["request_id"]
    assert "Retry-After" in blocked.headers
    assert blocked.headers["X-RateLimit-Remaining"] == "0"
