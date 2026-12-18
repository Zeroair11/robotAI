from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.db import get_db
from app.models.orm import User
from app.models.schemas import NfcCardCreate, NfcCardResponse
from app.services.nfc_service import NfcCardService

router = APIRouter(prefix="/nfc-cards", tags=["NFC Learning Cards"])


@router.get("", response_model=list[NfcCardResponse])
async def list_nfc_cards(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NfcCardResponse]:
    cards = await NfcCardService(db).list_cards(current_user.id)
    return [NfcCardResponse.model_validate(c) for c in cards]


@router.post("", response_model=NfcCardResponse, status_code=status.HTTP_201_CREATED)
async def create_nfc_card(
    payload: NfcCardCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NfcCardResponse:
    card = await NfcCardService(db).create_card(current_user.id, payload)
    return NfcCardResponse.model_validate(card)


@router.post("/seed-samples", response_model=list[NfcCardResponse], status_code=status.HTTP_201_CREATED)
async def seed_sample_nfc_cards(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[NfcCardResponse]:
    cards = await NfcCardService(db).seed_sample_cards(current_user.id)
    return [NfcCardResponse.model_validate(c) for c in cards]


@router.delete("/{card_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_nfc_card(
    card_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await NfcCardService(db).delete_card(current_user.id, card_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
