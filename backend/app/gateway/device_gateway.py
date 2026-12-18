from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.exceptions import ServiceUnavailableError, UnauthorizedError
from app.education.analytics import EducationAnalytics
from app.education.memory import EducationMemory
from app.education.pedagogy import build_education_system_prompt
from app.gateway.hub import ActiveDeviceSession, realtime_hub
from app.mcp.router import EDUCATION_LLM_TOOLS, MCPRouter
from app.middleware.ws_middleware import (
    DailyQuotaMiddleware,
    GuardrailMiddleware,
    TelemetryMiddleware,
    WSAuthMiddleware,
    WSRateLimitMiddleware,
)
from app.models.orm import Child, Device
from app.providers.base import LLMResponse, LLMStreamChunk, ToolCallRequest
from app.providers.factory import ProviderBundle, ProviderFactory
from app.providers.tts.edge_tts_provider import split_into_sentences
from app.providers.vad.codec import AudioCodec, AudioFormatSpec
from app.providers.vad.silero_vad import SileroVADDetector
from app.repositories.child_repo import ChildRepository
from app.repositories.device_repo import DeviceRepository
from app.repositories.nfc_repo import NfcCardRepository
from app.services.nfc_service import CATEGORY_TO_MODE
from app.services.provider_service import ProviderService

logger = logging.getLogger("edubot.device_gateway")
router = APIRouter()

_SENTENCE_BOUNDARY_RE = re.compile(r"([.!?…]+(?:\s+|$)|\n+)")


def _pop_ready_sentences(buf: str, *, max_clause_len: int = 115) -> tuple[list[str], str]:
    """
    Extracts complete sentences from an incremental LLM token buffer as soon as
    a sentence boundary (`.`, `!`, `?`, `…`, newline) or a long clause comma appears.
    Enables immediate per-sentence Output Guardrail + TTS streaming while LLM continues.
    """
    ready: list[str] = []
    remaining = buf

    while remaining:
        match = _SENTENCE_BOUNDARY_RE.search(remaining)
        if match:
            end_pos = match.end()
            candidate = remaining[:end_pos].strip()
            remaining = remaining[end_pos:]
            if candidate:
                ready.append(candidate)
            continue

        if len(remaining) >= max_clause_len:
            # Split cleanly at the last comma/semicolon/space before max_clause_len
            cut = -1
            for sep in (", ", "; ", ": "):
                idx = remaining.rfind(sep, 30, max_clause_len)
                if idx > cut:
                    cut = idx + 1
            if cut == -1:
                idx = remaining.rfind(" ", 30, max_clause_len)
                if idx != -1:
                    cut = idx
            if cut > 0:
                candidate = remaining[:cut].strip()
                remaining = remaining[cut:].lstrip()
                if candidate:
                    ready.append(candidate)
                continue
        break

    return ready, remaining


async def _load_device_and_child(
    session: AsyncSession, user_id: UUID, device_id: UUID
) -> tuple[Device | None, Child | None]:
    device = await DeviceRepository(session).get_by_id(user_id, device_id)
    if device is None:
        return None, None
    child = None
    if device.child_id is not None:
        child = await ChildRepository(session).get_by_id(user_id, device.child_id)
    return device, child


async def _persist_device_state(
    active: ActiveDeviceSession,
    *,
    status: str | None = None,
    emotion: str | None = None,
    mode: str | None = None,
    volume: int | None = None,
    battery: int | None = None,
) -> None:
    if status is not None:
        active.status = status
    if emotion is not None:
        active.emotion = emotion
    if mode is not None:
        active.mode = mode
    if volume is not None:
        max_vol = get_settings().system.education_defaults.max_volume_percent
        active.volume_percent = max(0, min(volume, max_vol))
    if battery is not None:
        active.battery_percent = max(0, min(battery, 100))

    async with get_session_factory()() as db:
        device, child = await _load_device_and_child(db, active.user_id, active.device_id)
        if device is None:
            return
        device.status = active.status
        device.emotion = active.emotion
        device.current_mode = active.mode
        device.volume_percent = active.volume_percent
        device.battery_percent = active.battery_percent
        device.last_seen_at = datetime.now(timezone.utc)
        await db.commit()

        used_min = 0
        if child is not None:
            used_min = await EducationAnalytics(db).get_daily_used_minutes(child.id)
        event = TelemetryMiddleware.build_device_state_event(
            device=device, child=child, daily_used_minutes=used_min
        )
        await realtime_hub.broadcast_to_parent(active.user_id, event)


async def _resolve_provider_bundle(db: AsyncSession, user_id: UUID) -> ProviderBundle:
    cfg, keys = await ProviderService(db).get_resolved_credentials(user_id)
    return ProviderFactory.build(cfg, keys)


async def _execute_voice_turn(
    active: ActiveDeviceSession,
    turn_id: int,
    *,
    user_text: str | None = None,
    pcm_audio: bytes | None = None,
) -> None:
    """
    Full educational voice turn pipeline executed as a cancellable asyncio.Task:
    1. DailyQuotaMiddleware (daily limit & quiet hours -> sleepy + self.sleep)
    2. Provider resolution (if missing API key -> friendly reminder notice)
    3. ASR / Gemini Direct Audio + Input GuardrailMiddleware (safety filter, PII mask, mood detection)
    4. Education Pedagogy + Memory + LLM (with MCP tools) + Output GuardrailMiddleware
    5. MCP Educational Tool execution (award_star, record_vocabulary, switch_mode)
    6. TTS streaming (cancellation-safe) + TelemetryMiddleware broadcast to /ws/parent
    """
    started_at = time.perf_counter()
    settings = get_settings()

    try:
        async with get_session_factory()() as db:
            device, child = await _load_device_and_child(db, active.user_id, active.device_id)
            if device is None:
                return

            analytics = EducationAnalytics(db)
            memory = EducationMemory(db)

            # Stage 3: DailyQuotaMiddleware (Quota & Quiet Hours)
            quota = await DailyQuotaMiddleware.check(db, child)
            if not quota.allowed:
                active.is_sleeping = True
                await _persist_device_state(active, status="sleeping", emotion="sleepy")
                notice_code = "QUIET_HOURS" if quota.reason == "quiet_hours" else "QUOTA_EXCEEDED"
                gentle_msg = quota.gentle_message or "Đã hết giờ chơi hôm nay rồi, chúc bé ngủ ngon nhé!"

                await active.send_json(
                    {
                        "type": "system_notice",
                        "code": notice_code,
                        "message": gentle_msg,
                        "session_id": active.session_id,
                    }
                )
                await active.send_json(
                    {
                        "type": "llm",
                        "text": gentle_msg,
                        "emotion": "sleepy",
                        "mood_tag": "calm",
                        "mode": active.mode,
                        "session_id": active.session_id,
                    }
                )
                await active.send_json(
                    MCPRouter.cmd_sleep(reason=quota.reason or "quota_reached", session_id=active.session_id)
                )

                alert = await analytics.create_parent_alert(
                    user_id=active.user_id,
                    child_id=child.id if child else None,
                    device_id=device.id,
                    alert_type=quota.reason or "quota_reached",
                    severity="info",
                    message=f"Robot đã chuyển sang chế độ ngủ ({quota.reason}): {gentle_msg}",
                )
                await db.commit()
                await realtime_hub.broadcast_to_parent(
                    active.user_id,
                    TelemetryMiddleware.build_alert_event(
                        alert_id=alert.id,
                        device_id=device.id,
                        child_id=child.id if child else None,
                        alert_type=alert.alert_type,
                        severity=alert.severity,
                        message=alert.message,
                    ),
                )
                return

            bundle = await _resolve_provider_bundle(db, active.user_id)

            # Ensure active conversation record when a child profile is linked
            conversation_id = active.conversation_id
            if child is not None and conversation_id is None:
                conv = await memory.get_or_create_active_conversation(
                    user_id=active.user_id,
                    child_id=child.id,
                    device_id=device.id,
                    mode=active.mode,
                )
                conversation_id = conv.id
                active.conversation_id = conv.id
                await db.commit()

            await _persist_device_state(active, status="thinking", emotion="curious")

            # Pre-check text input with GuardrailMiddleware BEFORE hitting any Cloud AI API
            child_name = child.name if child else "bé"
            child_age = child.age if child else 4
            child_age_group = child.age_group if child else "4-5"
            child_interests = child.interests if child else []
            child_blocked = child.blocked_keywords if child else []

            if user_text is not None:
                in_guard = GuardrailMiddleware.check_input(user_text, child)
                await active.send_json(
                    {"type": "stt", "text": in_guard.masked_text, "language": "vi", "session_id": active.session_id}
                )
                if conversation_id is not None:
                    await analytics.record_message(
                        user_id=active.user_id,
                        conversation_id=conversation_id,
                        role="child",
                        content_masked=in_guard.masked_text,
                        safety_flag=in_guard.safety_flag,
                        safety_reason=in_guard.safety_reason,
                        mood_tag=in_guard.mood_tag,
                    )
                await realtime_hub.broadcast_to_parent(
                    active.user_id,
                    TelemetryMiddleware.build_transcript_event(
                        device_id=device.id,
                        conversation_id=conversation_id,
                        role="child",
                        text=in_guard.masked_text,
                        mood_tag=in_guard.mood_tag,
                        safety_flag=in_guard.safety_flag,
                    ),
                )

                if in_guard.needs_parent_alert:
                    alert_msg = (
                        f"Bé {child_name} vừa nhắc nội dung bị chặn ({in_guard.safety_reason}): \"{in_guard.masked_text}\""
                        if in_guard.safety_flag
                        else f"Bé {child_name} có dấu hiệu cảm xúc '{in_guard.mood_tag}': \"{in_guard.masked_text}\""
                    )
                    alert = await analytics.create_parent_alert(
                        user_id=active.user_id,
                        child_id=child.id if child else None,
                        device_id=device.id,
                        alert_type=in_guard.alert_type or "safety_flag",
                        severity="warning" if in_guard.safety_flag else "info",
                        message=alert_msg,
                    )
                    await db.commit()
                    await realtime_hub.broadcast_to_parent(
                        active.user_id,
                        TelemetryMiddleware.build_alert_event(
                            alert_id=alert.id,
                            device_id=device.id,
                            child_id=child.id if child else None,
                            alert_type=alert.alert_type,
                            severity=alert.severity,
                            message=alert.message,
                        ),
                    )

                if not in_guard.allowed:
                    # Blocked by input guardrail -> do NOT call LLM; reply gently
                    reply_text = in_guard.safe_reply or "Mình cùng đổi sang chủ đề vui hơn nhé!"
                    latency_ms = int((time.perf_counter() - started_at) * 1000)
                    await _deliver_assistant_reply(
                        active=active,
                        db=db,
                        analytics=analytics,
                        bundle=bundle,
                        device=device,
                        child=child,
                        conversation_id=conversation_id,
                        turn_id=turn_id,
                        reply_text=reply_text,
                        emotion=in_guard.emotion,
                        mood_tag=in_guard.mood_tag,
                        latency_ms=latency_ms,
                    )
                    return

            # Verify AI API Key configured before calling Cloud LLM/ASR
            if not bundle.ai_ready:
                notice_msg = (
                    "Ba mẹ ơi, chưa có mã khóa Gemini API Key nên bạn robot chưa trò chuyện được. "
                    "Ba mẹ hãy vào mục Thiết bị -> Cấu hình Cloud AI để nhập khóa nhé!"
                )
                await active.send_json(
                    {
                        "type": "system_notice",
                        "code": "API_KEY_MISSING",
                        "message": notice_msg,
                        "session_id": active.session_id,
                    }
                )
                await _persist_device_state(active, status="idle", emotion="curious")
                return

            # Build pedagogical prompt & conversation memory
            history = (
                await memory.get_recent_history(active.user_id, conversation_id, limit=8)
                if conversation_id is not None
                else []
            )
            recent_vocab = (
                await memory.get_recent_vocabulary_words(active.user_id, child.id)
                if child is not None
                else []
            )
            system_prompt = build_education_system_prompt(
                child_name=child_name,
                age=child_age,
                age_group=child_age_group,
                mode=active.mode,
                interests=child_interests,
                recent_vocabulary=recent_vocab,
                blocked_keywords=child_blocked,
            )

            max_tokens = settings.system.education_defaults.max_output_tokens
            temperature = settings.system.ai_defaults.temperature
            child_mood = "calm"
            stream_iter: AsyncIterator[LLMStreamChunk] | None = None
            is_direct_audio_stream = False

            if pcm_audio is not None and user_text is None:
                wav_bytes = active.codec.pcm16_to_wav(pcm_audio)
                if bundle.direct_audio:
                    is_direct_audio_stream = True
                    stream_iter = bundle.llm.generate_from_audio_stream(
                        system_prompt=system_prompt,
                        wav_bytes=wav_bytes,
                        history=history,
                        tools=EDUCATION_LLM_TOOLS,
                        max_output_tokens=max_tokens,
                        temperature=temperature,
                    )
                else:
                    asr_res = await bundle.asr.transcribe(wav_bytes, language="vi")
                    in_guard = GuardrailMiddleware.check_input(asr_res.text, child)
                    child_mood = in_guard.mood_tag
                    await active.send_json(
                        {"type": "stt", "text": in_guard.masked_text, "language": asr_res.language, "session_id": active.session_id}
                    )
                    if conversation_id is not None:
                        await analytics.record_message(
                            user_id=active.user_id,
                            conversation_id=conversation_id,
                            role="child",
                            content_masked=in_guard.masked_text,
                            safety_flag=in_guard.safety_flag,
                            safety_reason=in_guard.safety_reason,
                            mood_tag=in_guard.mood_tag,
                        )
                    await realtime_hub.broadcast_to_parent(
                        active.user_id,
                        TelemetryMiddleware.build_transcript_event(
                            device_id=device.id,
                            conversation_id=conversation_id,
                            role="child",
                            text=in_guard.masked_text,
                            mood_tag=in_guard.mood_tag,
                            safety_flag=in_guard.safety_flag,
                        ),
                    )
                    if not in_guard.allowed:
                        latency_ms = int((time.perf_counter() - started_at) * 1000)
                        await _deliver_assistant_reply(
                            active=active,
                            db=db,
                            analytics=analytics,
                            bundle=bundle,
                            device=device,
                            child=child,
                            conversation_id=conversation_id,
                            turn_id=turn_id,
                            reply_text=in_guard.safe_reply or "Mình cùng nói chuyện vui hơn nhé!",
                            emotion="encouraging",
                            mood_tag=child_mood,
                            latency_ms=latency_ms,
                        )
                        return
                    stream_iter = bundle.llm.generate_stream(
                        system_prompt=system_prompt,
                        user_text=in_guard.masked_text,
                        history=history,
                        tools=EDUCATION_LLM_TOOLS,
                        max_output_tokens=max_tokens,
                        temperature=temperature,
                    )
            else:
                stream_iter = bundle.llm.generate_stream(
                    system_prompt=system_prompt,
                    user_text=user_text or "",
                    history=history,
                    tools=EDUCATION_LLM_TOOLS,
                    max_output_tokens=max_tokens,
                    temperature=temperature,
                )

            if turn_id != active.active_turn_id or stream_iter is None:
                return

            await _stream_llm_with_guardrails_and_tts(
                active=active,
                db=db,
                analytics=analytics,
                bundle=bundle,
                device=device,
                child=child,
                conversation_id=conversation_id,
                turn_id=turn_id,
                stream_iter=stream_iter,
                started_at=started_at,
                initial_mood=child_mood,
                is_direct_audio=is_direct_audio_stream,
            )

    except asyncio.CancelledError:
        logger.info("Voice turn %s cancelled for device %s (barge-in/remote control)", turn_id, active.device_id)
        raise
    except ServiceUnavailableError as exc:
        await active.send_json(
            {
                "type": "system_notice",
                "code": exc.code,
                "message": exc.message,
                "session_id": active.session_id,
            }
        )
        await _persist_device_state(active, status="idle", emotion="curious")
    except Exception:
        logger.exception("Voice turn failed on device %s", active.device_id)
        await active.send_json(
            {
                "type": "system_notice",
                "code": "TURN_PROCESSING_ERROR",
                "message": "Bạn robot đang hơi bối rối một chút, bé thử nói lại nhé!",
                "session_id": active.session_id,
            }
        )
        await _persist_device_state(active, status="idle", emotion="curious")


async def _stream_llm_with_guardrails_and_tts(
    *,
    active: ActiveDeviceSession,
    db: AsyncSession,
    analytics: EducationAnalytics,
    bundle: ProviderBundle,
    device: Device,
    child: Child | None,
    conversation_id: UUID | None,
    turn_id: int,
    stream_iter: AsyncIterator[LLMStreamChunk],
    started_at: float,
    initial_mood: str,
    is_direct_audio: bool,
) -> None:
    """
    End-to-end SSE -> Per-Sentence Output Guardrail -> Pipelined TTS -> MCP Tool Execution:
    1. Streams tokens from Gemini `:streamGenerateContent?alt=sse`.
    2. In Direct Audio mode, runs Input Guardrail immediately upon receiving `[transcript: ...]`.
    3. Extracts each complete sentence on the fly, runs `GuardrailMiddleware.check_output()` on
       EVERY sentence BEFORE pushing it to `SentenceTTSStreamer` (zero unsafe audio ever sent).
    4. Collects ALL `functionCall` MCP tools across the entire SSE stream (including final chunk).
    5. Executes MCP tools, commits DB, broadcasts live transcript to `/ws/parent`, and completes TTS.
    """
    tts_streamer = active.create_sentence_tts_streamer(
        synthesize_fn=lambda s: bundle.tts.synthesize(
            s,
            voice=bundle.tts_voice,
            rate=bundle.speech_rate,
        ),
        turn_id=turn_id,
        turn_started_at=started_at,
        is_broadcast=False,
    )

    child_mood = initial_mood
    final_emotion = "happy"
    sent_emotion_cmd = False
    transcript_handled = not is_direct_audio
    sentence_buf = ""
    safe_sentences: list[str] = []
    collected_tool_calls: list[ToolCallRequest] = []
    output_blocked = False
    input_blocked = False
    redirect_reply: str | None = None

    async def _handle_direct_audio_transcript(raw_transcript: str) -> bool:
        """Returns False if input guardrail blocks the turn."""
        nonlocal child_mood, transcript_handled, input_blocked, redirect_reply
        transcript_handled = True
        in_guard = GuardrailMiddleware.check_input(raw_transcript, child)
        child_mood = in_guard.mood_tag
        await active.send_json(
            {"type": "stt", "text": in_guard.masked_text, "language": "vi", "session_id": active.session_id}
        )
        if conversation_id is not None:
            await analytics.record_message(
                user_id=active.user_id,
                conversation_id=conversation_id,
                role="child",
                content_masked=in_guard.masked_text,
                safety_flag=in_guard.safety_flag,
                safety_reason=in_guard.safety_reason,
                mood_tag=in_guard.mood_tag,
            )
        await realtime_hub.broadcast_to_parent(
            active.user_id,
            TelemetryMiddleware.build_transcript_event(
                device_id=device.id,
                conversation_id=conversation_id,
                role="child",
                text=in_guard.masked_text,
                mood_tag=in_guard.mood_tag,
                safety_flag=in_guard.safety_flag,
            ),
        )
        if in_guard.needs_parent_alert:
            child_name = child.name if child else "bé"
            alert_msg = (
                f"Bé {child_name} vừa nhắc nội dung bị chặn ({in_guard.safety_reason}): \"{in_guard.masked_text}\""
                if in_guard.safety_flag
                else f"Bé {child_name} có dấu hiệu cảm xúc '{in_guard.mood_tag}': \"{in_guard.masked_text}\""
            )
            alert = await analytics.create_parent_alert(
                user_id=active.user_id,
                child_id=child.id if child else None,
                device_id=device.id,
                alert_type=in_guard.alert_type or "safety_flag",
                severity="warning" if in_guard.safety_flag else "info",
                message=alert_msg,
            )
            await db.commit()
            await realtime_hub.broadcast_to_parent(
                active.user_id,
                TelemetryMiddleware.build_alert_event(
                    alert_id=alert.id,
                    device_id=device.id,
                    child_id=child.id if child else None,
                    alert_type=alert.alert_type,
                    severity=alert.severity,
                    message=alert.message,
                ),
            )
        if not in_guard.allowed:
            input_blocked = True
            redirect_reply = in_guard.safe_reply or "Mình cùng nói chuyện vui hơn nhé!"
            return False
        return True

    async def _guard_and_enqueue_sentence(raw_sentence: str) -> bool:
        """
        Runs Output Guardrail on a single sentence BEFORE TTS synthesis.
        Returns False if blocked (halts further LLM streaming).
        """
        nonlocal output_blocked, redirect_reply, final_emotion, sent_emotion_cmd
        cleaned = raw_sentence.strip()
        if not cleaned:
            return True

        out_guard = GuardrailMiddleware.check_output(cleaned, child)
        if not out_guard.allowed:
            output_blocked = True
            final_emotion = out_guard.emotion or "encouraging"
            redirect_reply = out_guard.masked_text
            child_name = child.name if child else "bé"
            alert = await analytics.create_parent_alert(
                user_id=active.user_id,
                child_id=child.id if child else None,
                device_id=device.id,
                alert_type="safety_flag",
                severity="warning",
                message=f"Output Guardrail đã chặn câu trả lời không phù hợp với bé {child_name} ({out_guard.safety_reason}).",
            )
            await db.commit()
            await realtime_hub.broadcast_to_parent(
                active.user_id,
                TelemetryMiddleware.build_alert_event(
                    alert_id=alert.id,
                    device_id=device.id,
                    child_id=child.id if child else None,
                    alert_type=alert.alert_type,
                    severity=alert.severity,
                    message=alert.message,
                ),
            )
            return False

        if not sent_emotion_cmd:
            sent_emotion_cmd = True
            active.status = "speaking"
            active.emotion = final_emotion
            await active.send_json(MCPRouter.cmd_set_emotion(final_emotion, session_id=active.session_id))

        safe_sentences.append(out_guard.masked_text)
        await tts_streamer.push_sentence(out_guard.masked_text)
        return True

    try:
        async for chunk in stream_iter:
            if turn_id != active.active_turn_id:
                await tts_streamer.abort()
                return

            if chunk.emotion:
                final_emotion = chunk.emotion

            if chunk.tool_calls:
                collected_tool_calls.extend(chunk.tool_calls)

            if is_direct_audio and not transcript_handled and chunk.transcript:
                allowed = await _handle_direct_audio_transcript(chunk.transcript)
                if not allowed:
                    break

            if chunk.text_delta and not output_blocked and not input_blocked:
                if is_direct_audio and not transcript_handled:
                    await _handle_direct_audio_transcript("(Giọng nói của bé)")
                sentence_buf += chunk.text_delta
                ready, sentence_buf = _pop_ready_sentences(sentence_buf)
                for sent in ready:
                    ok = await _guard_and_enqueue_sentence(sent)
                    if not ok:
                        break
                if output_blocked:
                    break

        if turn_id != active.active_turn_id:
            await tts_streamer.abort()
            return

        if is_direct_audio and not transcript_handled:
            await _handle_direct_audio_transcript("(Giọng nói của bé)")

        # Handle Input or Output Guardrail interruption safely
        if input_blocked or output_blocked:
            await tts_streamer.abort()
            safe_text = redirect_reply or "Mình cùng nói chuyện thật vui và nhẹ nhàng nhé!"
            latency_ms = int((time.perf_counter() - started_at) * 1000)
            await _deliver_assistant_reply(
                active=active,
                db=db,
                analytics=analytics,
                bundle=bundle,
                device=device,
                child=child,
                conversation_id=conversation_id,
                turn_id=turn_id,
                reply_text=safe_text,
                emotion="encouraging",
                mood_tag=child_mood,
                latency_ms=latency_ms,
            )
            return

        # Flush any trailing sentence fragment through Output Guardrail -> TTS
        if sentence_buf.strip():
            ok = await _guard_and_enqueue_sentence(sentence_buf.strip())
            if not ok:
                await tts_streamer.abort()
                safe_text = redirect_reply or "Mình cùng nói chuyện thật vui và nhẹ nhàng nhé!"
                latency_ms = int((time.perf_counter() - started_at) * 1000)
                await _deliver_assistant_reply(
                    active=active,
                    db=db,
                    analytics=analytics,
                    bundle=bundle,
                    device=device,
                    child=child,
                    conversation_id=conversation_id,
                    turn_id=turn_id,
                    reply_text=safe_text,
                    emotion="encouraging",
                    mood_tag=child_mood,
                    latency_ms=latency_ms,
                )
                return

        # If Gemini returned ONLY functionCall(s) with no text, speak a warm reward phrase
        if not safe_sentences:
            fallback_text = (
                "Giỏi quá đi! Bạn robot tặng bé ngôi sao sáng lấp lánh nè!"
                if collected_tool_calls
                else "Bạn robot đang lắng nghe bé nè!"
            )
            await _guard_and_enqueue_sentence(fallback_text)

        final_reply = " ".join(safe_sentences).strip()

        # Execute ALL collected MCP educational tool calls (including end-of-stream calls!)
        mcp_cmds, switched_mode = await MCPRouter.execute_edu_tool_calls(
            tool_calls=collected_tool_calls,
            session=db,
            user_id=active.user_id,
            child_id=child.id if child else None,
            current_mode=active.mode,
            session_id=active.session_id,
        )
        if switched_mode:
            active.mode = switched_mode
            device.current_mode = switched_mode
        for cmd in mcp_cmds:
            await active.send_json(cmd)

        if child is not None:
            await analytics.record_turn_activity(
                active.user_id, child.id, active.mode, duration_seconds=30
            )

        latency_ms = int((time.perf_counter() - started_at) * 1000)
        if conversation_id is not None:
            await analytics.record_message(
                user_id=active.user_id,
                conversation_id=conversation_id,
                role="assistant",
                content_masked=final_reply,
                mood_tag=child_mood,
                latency_ms=latency_ms,
            )

        device.status = "speaking"
        device.emotion = final_emotion
        device.current_mode = active.mode
        device.last_seen_at = datetime.now(timezone.utc)
        await db.commit()

        await active.send_json(
            {
                "type": "llm",
                "text": final_reply,
                "emotion": final_emotion,
                "mood_tag": child_mood,
                "mode": active.mode,
                "latency_ms": latency_ms,
                "ttfa_ms": tts_streamer.ttfa_ms,
                "session_id": active.session_id,
            }
        )
        if not sent_emotion_cmd:
            await active.send_json(MCPRouter.cmd_set_emotion(final_emotion, session_id=active.session_id))

        await realtime_hub.broadcast_to_parent(
            active.user_id,
            TelemetryMiddleware.build_transcript_event(
                device_id=device.id,
                conversation_id=conversation_id,
                role="assistant",
                text=final_reply,
                mood_tag=child_mood,
                latency_ms=latency_ms,
            ),
        )

        # Wait for all pipelined TTS sentences to finish streaming & emit `tts: stop`
        await tts_streamer.finish_and_wait()

        if turn_id == active.active_turn_id:
            active.status = "idle"
            active.emotion = final_emotion
            device.status = "idle"
            device.emotion = final_emotion
            device.last_seen_at = datetime.now(timezone.utc)
            await db.commit()
            used_min = await analytics.get_daily_used_minutes(child.id) if child else 0
            await realtime_hub.broadcast_to_parent(
                active.user_id,
                TelemetryMiddleware.build_device_state_event(
                    device=device, child=child, daily_used_minutes=used_min
                ),
            )
    except asyncio.CancelledError:
        await tts_streamer.abort()
        raise
    except Exception:
        await tts_streamer.abort()
        raise


async def _deliver_assistant_reply(
    *,
    active: ActiveDeviceSession,
    db: AsyncSession,
    analytics: EducationAnalytics,
    bundle: ProviderBundle,
    device: Device,
    child: Child | None,
    conversation_id: UUID | None,
    turn_id: int,
    reply_text: str,
    emotion: str,
    mood_tag: str,
    latency_ms: int,
) -> None:
    if turn_id != active.active_turn_id:
        return

    if conversation_id is not None:
        await analytics.record_message(
            user_id=active.user_id,
            conversation_id=conversation_id,
            role="assistant",
            content_masked=reply_text,
            mood_tag=mood_tag,
            latency_ms=latency_ms,
        )
    await db.commit()

    await _persist_device_state(active, status="speaking", emotion=emotion)
    await active.send_json(
        {
            "type": "llm",
            "text": reply_text,
            "emotion": emotion,
            "mood_tag": mood_tag,
            "mode": active.mode,
            "latency_ms": latency_ms,
            "session_id": active.session_id,
        }
    )
    await active.send_json(MCPRouter.cmd_set_emotion(emotion, session_id=active.session_id))

    await realtime_hub.broadcast_to_parent(
        active.user_id,
        TelemetryMiddleware.build_transcript_event(
            device_id=device.id,
            conversation_id=conversation_id,
            role="assistant",
            text=reply_text,
            mood_tag=mood_tag,
            latency_ms=latency_ms,
        ),
    )

    sentences = split_into_sentences(reply_text)
    await active.stream_tts_pipelined(
        sentences=sentences,
        synthesize_fn=lambda s: bundle.tts.synthesize(
            s,
            voice=bundle.tts_voice,
            rate=bundle.speech_rate,
        ),
        turn_id=turn_id,
        is_broadcast=False,
    )

    if turn_id == active.active_turn_id:
        active.status = "idle"
        active.emotion = emotion
        device.status = "idle"
        device.emotion = emotion
        device.last_seen_at = datetime.now(timezone.utc)
        await db.commit()
        used_min = await analytics.get_daily_used_minutes(child.id) if child else 0
        await realtime_hub.broadcast_to_parent(
            active.user_id,
            TelemetryMiddleware.build_device_state_event(
                device=device, child=child, daily_used_minutes=used_min
            ),
        )


async def trigger_parent_broadcast(
    active: ActiveDeviceSession,
    message: str,
) -> None:
    """
    Immediately cancels any ongoing robot speech, synthesizes Mom/Dad's warm message,
    streams it to the robot speaker, and records it in the live transcript.
    """
    cleaned = message.strip()
    if not cleaned:
        return

    await active.cancel_active_turn("parent_broadcast", send_tts_stop=True)
    turn_id = active.active_turn_id

    async def _run_broadcast() -> None:
        try:
            async with get_session_factory()() as db:
                device, child = await _load_device_and_child(db, active.user_id, active.device_id)
                if device is None:
                    return

                bundle = await _resolve_provider_bundle(db, active.user_id)
                analytics = EducationAnalytics(db)
                memory = EducationMemory(db)

                conv_id = active.conversation_id
                if child is not None and conv_id is None:
                    conv = await memory.get_or_create_active_conversation(
                        user_id=active.user_id,
                        child_id=child.id,
                        device_id=device.id,
                        mode=active.mode,
                    )
                    conv_id = conv.id
                    active.conversation_id = conv_id

                if conv_id is not None:
                    await analytics.record_message(
                        user_id=active.user_id,
                        conversation_id=conv_id,
                        role="parent_broadcast",
                        content_masked=cleaned,
                        mood_tag="loving",
                    )
                active.status = "speaking"
                active.emotion = "loving"
                device.status = "speaking"
                device.emotion = "loving"
                device.last_seen_at = datetime.now(timezone.utc)
                await db.commit()
                used_min = await analytics.get_daily_used_minutes(child.id) if child else 0
                await realtime_hub.broadcast_to_parent(
                    active.user_id,
                    TelemetryMiddleware.build_device_state_event(
                        device=device, child=child, daily_used_minutes=used_min
                    ),
                )
                await active.send_json(MCPRouter.cmd_set_emotion("loving", session_id=active.session_id))
                await active.send_json(
                    {
                        "type": "llm",
                        "text": f"Lời nhắn từ Ba Mẹ: {cleaned}",
                        "emotion": "loving",
                        "is_broadcast": True,
                        "session_id": active.session_id,
                    }
                )
                await realtime_hub.broadcast_to_parent(
                    active.user_id,
                    TelemetryMiddleware.build_transcript_event(
                        device_id=device.id,
                        conversation_id=conv_id,
                        role="parent_broadcast",
                        text=cleaned,
                        mood_tag="loving",
                    ),
                )

                sentences = split_into_sentences(cleaned)
                await active.stream_tts_pipelined(
                    sentences=sentences,
                    synthesize_fn=lambda s: bundle.tts.synthesize(
                        s,
                        voice=bundle.tts_voice,
                        rate=bundle.speech_rate,
                    ),
                    turn_id=turn_id,
                    is_broadcast=True,
                )
                if turn_id == active.active_turn_id:
                    active.status = "idle"
                    active.emotion = "happy"
                    device.status = "idle"
                    device.emotion = "happy"
                    device.last_seen_at = datetime.now(timezone.utc)
                    await db.commit()
                    used_min = await analytics.get_daily_used_minutes(child.id) if child else 0
                    await realtime_hub.broadcast_to_parent(
                        active.user_id,
                        TelemetryMiddleware.build_device_state_event(
                            device=device, child=child, daily_used_minutes=used_min
                        ),
                    )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Parent broadcast failed for device %s", active.device_id)

    active.active_turn_task = asyncio.create_task(_run_broadcast())


@router.websocket("/ws/device")
async def device_websocket_endpoint(websocket: WebSocket) -> None:
    """Xiaozhi-compatible WebSocket gateway for ESP32-S3 N16R8 and Web Voice Simulator."""
    settings = get_settings()

    # Stage 1: WSAuthMiddleware
    try:
        async with get_session_factory()() as db:
            auth_ctx = await WSAuthMiddleware.authenticate(websocket, db)
            cfg, keys = await ProviderService(db).get_resolved_credentials(auth_ctx.user_id)
            bundle = ProviderFactory.build(cfg, keys)
    except UnauthorizedError as exc:
        await websocket.close(code=4001, reason=exc.message)
        return
    except Exception:
        await websocket.close(code=4001, reason="WebSocket authentication failed")
        return

    await websocket.accept()

    session_id = f"sess_{uuid.uuid4().hex[:10]}"
    age_group = auth_ctx.child.age_group if auth_ctx.child else "4-5"
    proto = settings.system.protocol

    active = ActiveDeviceSession(
        device_id=auth_ctx.device.id,
        user_id=auth_ctx.user_id,
        child_id=auth_ctx.child.id if auth_ctx.child else None,
        session_id=session_id,
        websocket=websocket,
        codec=AudioCodec(
            AudioFormatSpec(
                format=proto.audio_format,
                sample_rate=proto.sample_rate,
                channels=proto.channels,
                frame_duration_ms=proto.frame_duration_ms,
            )
        ),
        vad=SileroVADDetector(
            age_group=age_group,
            sample_rate=proto.sample_rate,
            frame_duration_ms=proto.frame_duration_ms,
        ),
        status="idle",
        emotion=auth_ctx.device.emotion or "happy",
        mode=auth_ctx.device.current_mode or settings.system.education_defaults.default_mode,
        volume_percent=auth_ctx.device.volume_percent,
        battery_percent=auth_ctx.device.battery_percent,
    )
    realtime_hub.register_device(active)
    await _persist_device_state(active, status="idle")

    def _spawn_turn(*, user_text: str | None = None, pcm_audio: bytes | None = None) -> None:
        active.active_turn_id += 1
        current_tid = active.active_turn_id
        active.active_turn_task = asyncio.create_task(
            _execute_voice_turn(active, current_tid, user_text=user_text, pcm_audio=pcm_audio)
        )

    try:
        while True:
            raw_msg = await websocket.receive()
            msg_type = raw_msg.get("type")
            if msg_type == "websocket.disconnect":
                break

            # --- Binary Audio Frame (Opus 60ms / PCM16) ---
            if raw_msg.get("bytes") is not None:
                if active.is_sleeping:
                    continue
                if not await WSRateLimitMiddleware.check_frame_allowed(active.device_id):
                    continue
                frame_bytes: bytes = raw_msg["bytes"]
                if len(frame_bytes) > proto.max_binary_frame_bytes:
                    continue

                pcm16 = active.codec.decode_frame_to_pcm16(frame_bytes)
                decision = active.vad.process_pcm16(pcm16)
                if decision.utterance_ended and decision.utterance_pcm:
                    if not await WSRateLimitMiddleware.check_turn_allowed(active.device_id):
                        await active.send_json(
                            {
                                "type": "system_notice",
                                "code": "RATE_LIMIT_EXCEEDED",
                                "message": "Bé nói nhanh quá, nghỉ một xíu rồi nói tiếp nhé!",
                            }
                        )
                        continue
                    await active.cancel_active_turn("new_utterance", send_tts_stop=False)
                    _spawn_turn(pcm_audio=decision.utterance_pcm)
                continue

            # --- JSON Control Frame ---
            text_payload = raw_msg.get("text")
            if not text_payload:
                continue

            try:
                data: dict[str, Any] = json.loads(text_payload)
            except json.JSONDecodeError:
                continue

            frame_type = str(data.get("type", "")).lower()

            if frame_type == "hello":
                active.client_type = str(data.get("client_type") or "esp32s3")
                audio_params = data.get("audio_params") or {}
                requested_fmt = str(audio_params.get("format") or proto.audio_format).lower()
                if requested_fmt not in ("opus", "pcm", "pcm16"):
                    requested_fmt = proto.audio_format
                active.codec = AudioCodec(
                    AudioFormatSpec(
                        format=requested_fmt,
                        sample_rate=int(audio_params.get("sample_rate") or proto.sample_rate),
                        channels=int(audio_params.get("channels") or proto.channels),
                        frame_duration_ms=int(audio_params.get("frame_duration") or proto.frame_duration_ms),
                    )
                )
                vad_preset = settings.system.vad_presets.for_age_group(age_group)
                await active.send_json(
                    {
                        "type": "hello",
                        "transport": "websocket",
                        "session_id": active.session_id,
                        "audio_params": {
                            "format": active.codec.spec.format,
                            "sample_rate": active.codec.spec.sample_rate,
                            "channels": active.codec.spec.channels,
                            "frame_duration": active.codec.spec.frame_duration_ms,
                        },
                        "child_profile": {
                            "name": auth_ctx.child.name if auth_ctx.child else "Bé",
                            "age": auth_ctx.child.age if auth_ctx.child else 4,
                            "age_group": age_group,
                            "mode": active.mode,
                            "vad_silence_timeout_ms": vad_preset.silence_timeout_ms,
                            "max_volume_percent": settings.system.education_defaults.max_volume_percent,
                            "chime_on_listen_start": settings.system.education_defaults.chime_on_listen_start,
                        },
                        "ai_ready": bundle.ai_ready,
                    }
                )

            elif frame_type == "listen":
                state = str(data.get("state", "")).lower()
                if state in ("start", "detect"):
                    active.is_sleeping = False
                    await active.cancel_active_turn("listen_start", send_tts_stop=True, only_if_running=True)
                    active.vad.reset()
                    await _persist_device_state(active, status="listening", emotion="curious")
                    if settings.system.education_defaults.chime_on_listen_start:
                        await active.send_json(
                            {"type": "chime", "sound": "listen_start", "session_id": active.session_id}
                        )
                elif state == "stop":
                    utterance = active.vad.flush()
                    if utterance and len(utterance) >= 640:
                        if await WSRateLimitMiddleware.check_turn_allowed(active.device_id):
                            _spawn_turn(pcm_audio=utterance)
                    else:
                        await _persist_device_state(active, status="idle")

            elif frame_type == "abort":
                reason = str(data.get("reason") or "barge_in")
                await active.cancel_active_turn(reason, send_tts_stop=True)
                active.vad.reset()
                await _persist_device_state(active, status="idle", emotion="curious")

            elif frame_type == "text_input":
                content = str(data.get("text", "")).strip()
                if not content:
                    continue
                if active.is_sleeping:
                    active.is_sleeping = False
                if not await WSRateLimitMiddleware.check_turn_allowed(active.device_id):
                    await active.send_json(
                        {
                            "type": "system_notice",
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Bé nói nhanh quá, nghỉ một xíu rồi nói tiếp nhé!",
                        }
                    )
                    continue
                await active.cancel_active_turn("new_text_input", send_tts_stop=True, only_if_running=True)
                _spawn_turn(user_text=content)

            elif frame_type == "touch":
                gesture = str(data.get("gesture") or "pat")
                active.is_sleeping = False
                await active.send_json(
                    {"type": "chime", "sound": "pat_giggle", "session_id": active.session_id}
                )
                await active.send_json(MCPRouter.cmd_play_sfx("giggle", session_id=active.session_id))
                await active.send_json(MCPRouter.cmd_set_emotion("loving", session_id=active.session_id))
                await active.send_json(
                    {
                        "type": "llm",
                        "text": "Hihi nhột quá! Bạn robot thích được bé xoa đầu lắm luôn nè!",
                        "emotion": "loving",
                        "gesture": gesture,
                        "session_id": active.session_id,
                    }
                )
                await _persist_device_state(active, status="idle", emotion="loving")

            elif frame_type == "nfc":
                uid = str(data.get("uid", "")).strip().upper().replace(" ", "")
                if not uid:
                    continue
                async with get_session_factory()() as db:
                    card = await NfcCardRepository(db).get_by_uid(active.user_id, uid)
                if card is None:
                    await active.send_json(
                        {
                            "type": "system_notice",
                            "code": "NFC_CARD_UNKNOWN",
                            "message": f"Chưa đăng ký thẻ NFC ({uid}). Ba mẹ hãy thêm thẻ trong mục Thiết bị -> Thẻ học NFC nhé!",
                            "uid": uid,
                            "session_id": active.session_id,
                        }
                    )
                    continue

                active.is_sleeping = False
                if not await WSRateLimitMiddleware.check_turn_allowed(active.device_id):
                    await active.send_json(
                        {
                            "type": "system_notice",
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Bé quẹt thẻ nhanh quá, nghỉ một xíu rồi quẹt tiếp nhé!",
                        }
                    )
                    continue

                await active.cancel_active_turn("nfc_card_scanned", send_tts_stop=True, only_if_running=True)

                # Switch mode subtly to match card learning category (ANIMAL/LETTER -> wordplay, STORY -> storyteller, HABIT -> goodhabits)
                suggested_mode = CATEGORY_TO_MODE.get(card.category)
                if suggested_mode and suggested_mode != active.mode:
                    await _persist_device_state(active, mode=suggested_mode)

                await active.send_json(
                    {
                        "type": "nfc_ack",
                        "uid": card.uid,
                        "title": card.title,
                        "category": card.category,
                        "sfx_id": card.sfx_id,
                        "session_id": active.session_id,
                    }
                )
                if card.sfx_id:
                    await active.send_json(MCPRouter.cmd_play_sfx(card.sfx_id, session_id=active.session_id))

                nfc_prompt = (
                    f"[Quẹt thẻ học NFC '{card.title}' ({card.category})] "
                    f"{card.prompt_hint or f'Hãy trò chuyện thật vui về chủ đề {card.title} và dạy từ vựng cho bé!'}"
                )
                _spawn_turn(user_text=nfc_prompt)

            elif frame_type == "telemetry":
                battery = data.get("battery_percent")
                await _persist_device_state(
                    active,
                    battery=int(battery) if battery is not None else None,
                )

            elif frame_type == "ping":
                await active.send_json(
                    {"type": "pong", "ts": data.get("ts", int(time.time() * 1000))}
                )

            elif frame_type == "mcp":
                logger.debug("Received MCP ack/response from device %s: %s", active.device_id, data.get("payload"))

    except WebSocketDisconnect:
        pass
    finally:
        await realtime_hub.unregister_device(active.device_id)
        await _persist_device_state(active, status="offline")
