from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, require_admin
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import OTACheckRequest, OTAReleaseResponse
from app.services.ota_service import OTAService

router = APIRouter(prefix="/ota", tags=["OTA & Firmware"])


@router.post("/check")
async def ota_check(
    payload: OTACheckRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Public Xiaozhi-style endpoint polled by ESP32-S3 for 6-digit activation & OTA updates."""
    return await OTAService(db, request=request).check_ota_and_activation(payload)


@router.get("/releases", response_model=list[OTAReleaseResponse])
async def list_ota_releases(
    request: Request,
    board_profile: str | None = Query(default=None),
    release_type: str | None = Query(default=None),
    _current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[OTAReleaseResponse]:
    """Authenticated parents/admins can list firmware binaries (also used by Web Flasher)."""
    return await OTAService(db, request=request).list_releases(
        board_profile=board_profile,
        release_type=release_type,
    )


@router.post("/releases", response_model=OTAReleaseResponse, status_code=status.HTTP_201_CREATED)
async def upload_ota_release(
    request: Request,
    version: str = Form(...),
    board_profile: str = Form(default="esp32s3-n16r8"),
    chip_model: str = Form(default="esp32s3"),
    release_type: str = Form(default="app"),
    release_notes: str = Form(default=""),
    file: UploadFile = File(...),
    admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> OTAReleaseResponse:
    """ADMIN only: upload firmware .bin to persistent storage/ota_bins with SHA-256 verification."""
    return await OTAService(db, request=request).upload_release(
        admin_user_id=admin_user.id,
        version=version,
        board_profile=board_profile,
        chip_model=chip_model,
        release_type=release_type,
        release_notes=release_notes,
        file=file,
    )


@router.delete("/releases/{release_id}")
async def delete_ota_release(
    release_id: UUID,
    _admin_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await OTAService(db).delete_release(release_id)
    return {"success": True, "message": "Đã xóa bản phát hành firmware."}


@router.get("/download/{filename}")
async def download_ota_binary(
    filename: str,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Downloads firmware binary for ESP32-S3 HTTPS OTA or Frontend Web Flasher."""
    file_path, release = await OTAService(db).resolve_download_file(filename)
    return FileResponse(
        path=file_path,
        filename=release.filename,
        media_type="application/octet-stream",
        headers={
            "X-Firmware-Version": release.version,
            "X-Checksum-SHA256": release.checksum_sha256,
        },
    )
