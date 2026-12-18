from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import auth, children, devices, nfc_cards, ota, parent_monitor, providers, reports, safety, system

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(system.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(children.router)
api_v1_router.include_router(devices.router)
api_v1_router.include_router(nfc_cards.router)
api_v1_router.include_router(parent_monitor.router)
api_v1_router.include_router(providers.router)
api_v1_router.include_router(safety.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(ota.router)
