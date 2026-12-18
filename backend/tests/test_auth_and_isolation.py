from __future__ import annotations

from uuid import UUID

import pytest

from app.models.orm import ParentAlert


async def _register_user(client, email: str, full_name: str, password: str = "Parent@12345") -> dict:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_auth_lifecycle_refresh_rotation_and_logout(test_env: dict) -> None:
    client = test_env["client"]
    reg = await _register_user(client, "mom@example.com", "Mẹ Bé Bống")

    # /me works with access token
    me = await client.get("/api/v1/auth/me", headers=_auth_header(reg["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "mom@example.com"
    assert me.json()["role"] == "PARENT"

    # Refresh rotates refresh token and revokes the old one
    ref = await client.post("/api/v1/auth/refresh", json={"refresh_token": reg["refresh_token"]})
    assert ref.status_code == 200
    new_tokens = ref.json()
    assert new_tokens["refresh_token"] != reg["refresh_token"]

    reused = await client.post("/api/v1/auth/refresh", json={"refresh_token": reg["refresh_token"]})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "REFRESH_REVOKED"

    # Logout revokes active refresh token
    out = await client.post("/api/v1/auth/logout", json={"refresh_token": new_tokens["refresh_token"]})
    assert out.status_code == 200
    after_logout = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": new_tokens["refresh_token"]}
    )
    assert after_logout.status_code == 401


@pytest.mark.asyncio
async def test_strict_multi_user_data_isolation(test_env: dict, db_session) -> None:
    """User A and User B must have zero cross-visibility or mutation rights over each other's resources."""
    client = test_env["client"]
    user_a = await _register_user(client, "family_a@example.com", "Gia đình A")
    user_b = await _register_user(client, "family_b@example.com", "Gia đình B")

    headers_a = _auth_header(user_a["access_token"])
    headers_b = _auth_header(user_b["access_token"])

    # 1. User A creates a 4-year-old child
    child_resp = await client.post(
        "/api/v1/children",
        headers=headers_a,
        json={
            "name": "Bé Bống",
            "age": 4,
            "interests": ["khủng long", "vũ trụ"],
            "default_mode": "curiosity",
            "daily_limit_minutes": 30,
            "blocked_keywords": ["ma quái"],
        },
    )
    assert child_resp.status_code == 201
    child_a = child_resp.json()
    assert child_a["age_group"] == "4-5"
    child_a_id = child_a["id"]

    # 2. User A provisions a simulator device linked to Child A
    sim_resp = await client.post(
        "/api/v1/devices/simulator",
        headers=headers_a,
        json={"name": "Robot Gấu Bông A", "child_id": child_a_id},
    )
    assert sim_resp.status_code == 200
    device_a_id = sim_resp.json()["device"]["id"]

    # 3. User A saves an encrypted Gemini API key
    prov_resp = await client.put(
        "/api/v1/providers/config",
        headers=headers_a,
        json={"gemini_api_key": "mock-family-a-gemini-key-for-unit-test-001"},
    )
    assert prov_resp.status_code == 200
    assert prov_resp.json()["ai_ready"] is True
    assert prov_resp.json()["masked_keys"]["gemini"] == "mock****-001"
    assert "gemini-key-for-unit-test" not in prov_resp.text

    # 4. Create a ParentAlert for User A directly in DB
    alert_a = ParentAlert(
        user_id=UUID(user_a["user"]["id"]),
        child_id=UUID(child_a_id),
        device_id=UUID(device_a_id),
        alert_type="safety_flag",
        severity="warning",
        message="Phát hiện từ khóa bị chặn",
    )
    db_session.add(alert_a)
    await db_session.commit()
    await db_session.refresh(alert_a)

    # === Verify User B CANNOT read, update, or delete ANY of User A's resources ===
    assert (await client.get("/api/v1/children", headers=headers_b)).json() == []
    assert (await client.get(f"/api/v1/children/{child_a_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(f"/api/v1/children/{child_a_id}", headers=headers_b, json={"name": "Hacked"})
    ).status_code == 404
    assert (await client.delete(f"/api/v1/children/{child_a_id}", headers=headers_b)).status_code == 404

    assert (await client.get("/api/v1/devices", headers=headers_b)).json() == []
    assert (await client.get(f"/api/v1/devices/{device_a_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(f"/api/v1/devices/{device_a_id}", headers=headers_b, json={"name": "Stolen"})
    ).status_code == 404
    assert (await client.delete(f"/api/v1/devices/{device_a_id}", headers=headers_b)).status_code == 404

    # Safety, reports & alerts isolation
    assert (
        await client.patch(
            f"/api/v1/safety/children/{child_a_id}",
            headers=headers_b,
            json={"daily_limit_minutes": 120},
        )
    ).status_code == 404
    assert (await client.get(f"/api/v1/reports/children/{child_a_id}", headers=headers_b)).status_code == 404
    assert (await client.get("/api/v1/safety/alerts", headers=headers_b)).json() == []
    assert (
        await client.post(f"/api/v1/safety/alerts/{alert_a.id}/read", headers=headers_b)
    ).status_code == 404

    # Provider config isolation (User B does NOT see User A's API key)
    prov_b = await client.get("/api/v1/providers/config", headers=headers_b)
    assert prov_b.status_code == 200
    assert prov_b.json()["ai_ready"] is False
    assert prov_b.json()["masked_keys"]["gemini"] is None

    # User A's child and device remain intact
    check_a = await client.get(f"/api/v1/children/{child_a_id}", headers=headers_a)
    assert check_a.status_code == 200
    assert check_a.json()["name"] == "Bé Bống"

    # Validation guardrails: volume > 75% and age outside 2..7 rejected
    vol_bad = await client.patch(
        f"/api/v1/devices/{device_a_id}", headers=headers_a, json={"volume_percent": 90}
    )
    assert vol_bad.status_code == 422
    age_bad = await client.post(
        "/api/v1/children", headers=headers_a, json={"name": "Bé Lớn", "age": 10}
    )
    assert age_bad.status_code == 422
