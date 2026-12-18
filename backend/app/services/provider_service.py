from __future__ import annotations

import json
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_secret, encrypt_secret, mask_api_key
from app.models.orm import ProviderConfig
from app.models.schemas import ProviderConfigResponse, ProviderConfigUpdate
from app.repositories.provider_repo import ProviderConfigRepository


class ProviderService:
    KEY_FIELDS = ("gemini", "deepgram", "openai", "elevenlabs")

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ProviderConfigRepository(session)
        self.settings = get_settings()

    def _decrypt_keys_map(self, encrypted_blob: str | None) -> dict[str, str]:
        if not encrypted_blob:
            return {}
        raw = decrypt_secret(encrypted_blob, self.settings)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(k): str(v) for k, v in parsed.items() if v}
        except json.JSONDecodeError:
            # Backward compatibility if a single raw Gemini key was stored
            return {"gemini": raw}
        return {}

    def _effective_keys(self, user_keys: dict[str, str]) -> dict[str, str]:
        env_map = {
            "gemini": self.settings.gemini_api_key.strip(),
            "deepgram": self.settings.deepgram_api_key.strip(),
            "openai": self.settings.openai_api_key.strip(),
            "elevenlabs": self.settings.elevenlabs_api_key.strip(),
        }
        return {k: (user_keys.get(k) or env_map.get(k) or "") for k in self.KEY_FIELDS}

    def _is_ai_ready(self, cfg: ProviderConfig | None, effective_keys: dict[str, str]) -> bool:
        llm = cfg.llm_provider if cfg else self.settings.system.ai_defaults.llm_provider
        if llm == "gemini":
            return bool(effective_keys.get("gemini"))
        if llm == "openai":
            return bool(effective_keys.get("openai"))
        return False

    async def get_resolved_credentials(self, user_id: UUID) -> tuple[ProviderConfigResponse, dict[str, str]]:
        """Internal helper for Voice Gateway / Cloud AI Providers returning decrypted keys."""
        record = await self.repo.get_for_user(user_id)
        user_keys = self._decrypt_keys_map(record.api_key_encrypted if record else None)
        effective = self._effective_keys(user_keys)
        response = self._to_response(user_id, record, user_keys, effective)
        return response, effective

    def _to_response(
        self,
        user_id: UUID,
        record: ProviderConfig | None,
        user_keys: dict[str, str],
        effective_keys: dict[str, str],
    ) -> ProviderConfigResponse:
        defaults = self.settings.system.ai_defaults
        edu_defaults = self.settings.system.education_defaults
        masked = {
            k: (mask_api_key(user_keys[k]) if user_keys.get(k) else ("ENV_CONFIGURED" if effective_keys.get(k) else None))
            for k in self.KEY_FIELDS
        }
        return ProviderConfigResponse(
            id=record.id if record else None,
            user_id=user_id,
            asr_provider=record.asr_provider if record else defaults.asr_provider,
            llm_provider=record.llm_provider if record else defaults.llm_provider,
            llm_model=record.llm_model if record else defaults.llm_model,
            tts_provider=record.tts_provider if record else defaults.tts_provider,
            tts_voice=record.tts_voice if record else defaults.tts_voice_vi,
            speech_rate=record.speech_rate if record else edu_defaults.default_speech_rate,
            masked_keys=masked,
            ai_ready=self._is_ai_ready(record, effective_keys),
            updated_at=record.updated_at if record else None,
        )

    async def get_config(self, user_id: UUID) -> ProviderConfigResponse:
        response, _ = await self.get_resolved_credentials(user_id)
        return response

    async def update_config(self, user_id: UUID, payload: ProviderConfigUpdate) -> ProviderConfigResponse:
        record = await self.repo.get_for_user(user_id)
        defaults = self.settings.system.ai_defaults
        edu_defaults = self.settings.system.education_defaults

        if record is None:
            record = ProviderConfig(
                user_id=user_id,
                asr_provider=defaults.asr_provider,
                llm_provider=defaults.llm_provider,
                llm_model=defaults.llm_model,
                tts_provider=defaults.tts_provider,
                tts_voice=defaults.tts_voice_vi,
                speech_rate=edu_defaults.default_speech_rate,
            )
            await self.repo.add(record)

        data = payload.model_dump(exclude_unset=True)
        for field in ("asr_provider", "llm_provider", "llm_model", "tts_provider", "tts_voice", "speech_rate"):
            if field in data and data[field] is not None:
                setattr(record, field, data[field])

        current_keys = self._decrypt_keys_map(record.api_key_encrypted)
        key_mapping = {
            "gemini_api_key": "gemini",
            "deepgram_api_key": "deepgram",
            "openai_api_key": "openai",
            "elevenlabs_api_key": "elevenlabs",
        }
        keys_changed = False
        for req_field, key_name in key_mapping.items():
            if req_field in data and data[req_field] is not None:
                cleaned = data[req_field].strip()
                if cleaned == "":
                    current_keys.pop(key_name, None)
                elif "****" not in cleaned and cleaned != "ENV_CONFIGURED":
                    current_keys[key_name] = cleaned
                keys_changed = True

        if keys_changed:
            record.api_key_encrypted = (
                encrypt_secret(json.dumps(current_keys), self.settings) if current_keys else None
            )

        await self.session.commit()
        await self.session.refresh(record)

        effective = self._effective_keys(current_keys)
        return self._to_response(user_id, record, current_keys, effective)
