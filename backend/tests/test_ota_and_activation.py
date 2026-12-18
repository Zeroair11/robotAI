from __future__ import annotations

import hashlib

import pytest


@pytest.mark.asyncio
async def test_xiaozhi_ota_activation_rbac_and_binary_download(test_env: dict) -> None:
    client = test_env["client"]
    settings = test_env["settings"]

    # 1. Brand-new ESP32-S3 N16R8 polls POST /api/v1/ota/check
    mac = "AA:BB:CC:DD:EE:01"
    check1 = await client.post(
        "/api/v1/ota/check",
        json={
            "mac_address": mac,
            "chip_model": "esp32s3",
            "board_profile": "esp32s3-n16r8",
            "firmware_version": "1.0.0",
            "flash_size_mb": 16,
            "psram_size_mb": 8,
        },
    )
    assert check1.status_code == 200
    body1 = check1.json()
    assert body1["activated"] is False
    code = body1["activation"]["code"]
    assert len(code) == 6 and code.isdigit()

    # Polling again reuses the same 6-digit code during TTL
    check2 = await client.post(
        "/api/v1/ota/check",
        json={"mac_address": mac, "firmware_version": "1.0.0"},
    )
    assert check2.json()["activation"]["code"] == code

    # 2. Parent A registers, creates a child, and activates robot with 6-digit code
    reg_a = await client.post(
        "/api/v1/auth/register",
        json={"email": "parent_ota@example.com", "password": "Parent@12345", "full_name": "Ba Bống"},
    )
    token_a = reg_a.json()["access_token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    child_resp = await client.post(
        "/api/v1/children",
        headers=headers_a,
        json={"name": "Bé Bống", "age": 5, "default_mode": "miniquiz"},
    )
    child_id = child_resp.json()["id"]

    act_resp = await client.post(
        "/api/v1/devices/activate",
        headers=headers_a,
        json={"activation_code": code, "name": "EduBot Phòng Ngủ", "child_id": child_id},
    )
    assert act_resp.status_code == 200
    dev = act_resp.json()
    assert dev["is_activated"] is True
    assert dev["mac_address"] == mac
    assert dev["child_id"] == child_id
    assert dev["current_mode"] == "miniquiz"

    # Reusing the same 6-digit code by another parent fails cleanly
    reg_b = await client.post(
        "/api/v1/auth/register",
        json={"email": "parent_other@example.com", "password": "Parent@12345", "full_name": "Phụ huynh B"},
    )
    headers_b = {"Authorization": f"Bearer {reg_b.json()['access_token']}"}
    hijack = await client.post(
        "/api/v1/devices/activate",
        headers=headers_b,
        json={"activation_code": code, "name": "Hijack Bot"},
    )
    assert hijack.status_code == 422
    assert hijack.json()["error"]["code"] == "INVALID_ACTIVATION_CODE"

    # 3. Robot polls /api/v1/ota/check again -> now activated with WS token
    check_active = await client.post(
        "/api/v1/ota/check",
        json={"mac_address": mac, "board_profile": "esp32s3-n16r8", "firmware_version": "1.0.0"},
    )
    assert check_active.status_code == 200
    active_body = check_active.json()
    assert active_body["activated"] is True
    assert active_body["websocket"]["token"]
    assert active_body["websocket"]["protocol_version"] == 1
    assert active_body["firmware"]["has_update"] is False

    # 4. RBAC check: PARENT cannot upload OTA firmware
    fake_bin = b"\xe9\x04\x02\x20EDUBOT-ESP32S3-FIRMWARE-V1.1.0-PAYLOAD" * 64
    forbidden_upload = await client.post(
        "/api/v1/ota/releases",
        headers=headers_a,
        data={"version": "1.1.0", "board_profile": "esp32s3-n16r8", "release_type": "app"},
        files={"file": ("edubot_v1.1.0.bin", fake_bin, "application/octet-stream")},
    )
    assert forbidden_upload.status_code == 403

    # 5. ADMIN logs in and uploads v1.1.0 firmware to storage/ota_bins
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": settings.initial_admin_email,
            "password": settings.initial_admin_password,
        },
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    upload_resp = await client.post(
        "/api/v1/ota/releases",
        headers=admin_headers,
        data={
            "version": "1.1.0",
            "board_profile": "esp32s3-n16r8",
            "chip_model": "esp32s3",
            "release_type": "app",
            "release_notes": "Cải thiện WakeNet và LVGL animation",
        },
        files={"file": ("edubot_v1.1.0.bin", fake_bin, "application/octet-stream")},
    )
    assert upload_resp.status_code == 201, upload_resp.text
    rel = upload_resp.json()
    expected_sha256 = hashlib.sha256(fake_bin).hexdigest()
    assert rel["checksum_sha256"] == expected_sha256
    assert rel["file_size_bytes"] == len(fake_bin)

    # 6. Robot on 1.0.0 polls /ota/check -> receives has_update=True + download URL + SHA256
    check_update = await client.post(
        "/api/v1/ota/check",
        json={"mac_address": mac, "board_profile": "esp32s3-n16r8", "firmware_version": "1.0.0"},
    )
    fw = check_update.json()["firmware"]
    assert fw["has_update"] is True
    assert fw["version"] == "1.1.0"
    assert fw["checksum_sha256"] == expected_sha256

    # 7. Download .bin and verify exact bytes & header checksum
    dl = await client.get(f"/api/v1/ota/download/{rel['filename']}")
    assert dl.status_code == 200
    assert dl.content == fake_bin
    assert dl.headers["X-Checksum-SHA256"] == expected_sha256


@pytest.mark.asyncio
async def test_ota_storage_auto_sync_for_prebuilt_merged_binary(test_env: dict) -> None:
    """Files placed directly in storage/ota_bins (e.g. by build_merged_bin.py) must auto-appear in Web Flasher."""
    import json

    client = test_env["client"]
    ota_dir = test_env["ota_dir"]

    # Register a regular parent (Web Flasher user)
    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "flasher_parent@example.com", "password": "Parent@12345", "full_name": "Ba Web Flasher"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Drop a prebuilt merged binary + manifest directly into storage/ota_bins
    merged_bytes = b"\xe9\x04\x02\x20MERGED-ESP32S3-N16R8-IMAGE" * 128
    merged_sha = hashlib.sha256(merged_bytes).hexdigest()
    bin_name = "edubot-esp32s3-n16r8-v1.0.0-merged.bin"
    (ota_dir / bin_name).write_bytes(merged_bytes)
    (ota_dir / "edubot-esp32s3-n16r8-v1.0.0-manifest.json").write_text(
        json.dumps({"merged": {"filename": bin_name, "checksum_sha256": merged_sha}}),
        encoding="utf-8",
    )

    # Calling GET /api/v1/ota/releases auto-syncs and returns it immediately
    list_resp = await client.get("/api/v1/ota/releases", headers=headers)
    assert list_resp.status_code == 200
    releases = list_resp.json()
    assert len(releases) == 1
    assert releases[0]["filename"] == bin_name
    assert releases[0]["release_type"] == "merged"
    assert releases[0]["version"] == "1.0.0"
    assert releases[0]["checksum_sha256"] == merged_sha

    # Downloading via /api/v1/ota/download/{filename} serves exact bytes
    dl = await client.get(f"/api/v1/ota/download/{bin_name}")
    assert dl.status_code == 200
    assert dl.content == merged_bytes


@pytest.mark.asyncio
async def test_ota_check_auto_detects_lan_host_and_forwarded_https_proto(
    test_env: dict, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When SERVER_PUBLIC_URL is empty, POST /api/v1/ota/check auto-derives ws/http URLs from Host & X-Forwarded-Proto."""
    from app.core.config import get_settings

    client = test_env["client"]
    settings = test_env["settings"]

    monkeypatch.setenv("SERVER_PUBLIC_URL", "")
    monkeypatch.setenv("PUBLIC_BASE_URL", "")
    monkeypatch.setenv("PUBLIC_WS_URL", "")
    get_settings.cache_clear()

    mac = "AA:BB:CC:DD:EE:99"
    check_init = await client.post("/api/v1/ota/check", json={"mac_address": mac, "firmware_version": "1.0.0"})
    code = check_init.json()["activation"]["code"]

    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "lan_zero_cfg@example.com", "password": "Parent@12345", "full_name": "Ba LAN"},
    )
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    act = await client.post(
        "/api/v1/devices/activate",
        headers=headers,
        json={"activation_code": code, "name": "ESP32 LAN Bot"},
    )
    assert act.status_code == 200

    # Admin uploads v1.2.0 app release
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={"email": settings.initial_admin_email, "password": settings.initial_admin_password},
    )
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}
    up = await client.post(
        "/api/v1/ota/releases",
        headers=admin_headers,
        data={"version": "1.2.0", "board_profile": "esp32s3-n16r8", "release_type": "app"},
        files={"file": ("edubot_v1.2.0.bin", b"\xe9\x04\x02\x20LAN_OTA" * 32, "application/octet-stream")},
    )
    assert up.status_code == 201

    # 1. ESP32-S3 polling over LAN (Host: 192.168.1.5:8000, HTTP)
    lan_res = await client.post(
        "/api/v1/ota/check",
        headers={"Host": "192.168.1.5:8000"},
        json={"mac_address": mac, "board_profile": "esp32s3-n16r8", "firmware_version": "1.0.0"},
    )
    assert lan_res.status_code == 200
    lan_body = lan_res.json()
    assert lan_body["websocket"]["url"] == "ws://192.168.1.5:8000/ws/device"
    assert lan_body["firmware"]["url"].startswith("http://192.168.1.5:8000/api/v1/ota/download/")

    # 2. Device polling behind HTTPS reverse proxy / Cloudflare Tunnel
    tunnel_res = await client.post(
        "/api/v1/ota/check",
        headers={"Host": "edubot-demo.trycloudflare.com", "X-Forwarded-Proto": "https"},
        json={"mac_address": mac, "board_profile": "esp32s3-n16r8", "firmware_version": "1.0.0"},
    )
    assert tunnel_res.status_code == 200
    tunnel_body = tunnel_res.json()
    assert tunnel_body["websocket"]["url"] == "wss://edubot-demo.trycloudflare.com/ws/device"
    assert tunnel_body["firmware"]["url"].startswith("https://edubot-demo.trycloudflare.com/api/v1/ota/download/")
    get_settings.cache_clear()

