from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import WebSocket

from app.providers.base import TTSResult
from app.providers.vad.codec import AudioCodec, AudioFormatSpec
from app.providers.vad.silero_vad import SileroVADDetector

logger = logging.getLogger("edubot.hub")


@dataclass
class ActiveDeviceSession:
    device_id: UUID
    user_id: UUID
    child_id: UUID | None
    session_id: str
    websocket: WebSocket
    client_type: str = "esp32s3"
    codec: AudioCodec = field(default_factory=lambda: AudioCodec(AudioFormatSpec()))
    vad: SileroVADDetector = field(default_factory=lambda: SileroVADDetector(age_group="4-5"))
    conversation_id: UUID | None = None
    status: str = "idle"
    emotion: str = "happy"
    mode: str = "storyteller"
    volume_percent: int = 60
    battery_percent: int = 100
    is_sleeping: bool = False
    is_speaking: bool = False
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    active_turn_task: asyncio.Task | None = None
    active_turn_id: int = 0

    async def send_json(self, payload: dict[str, Any]) -> bool:
        async with self.send_lock:
            try:
                await self.websocket.send_json(payload)
                return True
            except Exception as exc:
                logger.debug("Failed sending JSON to device %s: %s", self.device_id, exc)
                return False

    async def send_bytes(self, data: bytes) -> bool:
        async with self.send_lock:
            try:
                await self.websocket.send_bytes(data)
                return True
            except Exception as exc:
                logger.debug("Failed sending binary audio to device %s: %s", self.device_id, exc)
                return False

    async def cancel_active_turn(
        self,
        reason: str,
        *,
        send_tts_stop: bool = True,
        only_if_running: bool = False,
    ) -> bool:
        """
        Immediately cancels any in-flight LLM/TTS/Broadcast asyncio task to prevent
        overlapping speech (Barge-in / Instant Sleep / Parent Broadcast preemption).
        """
        self.active_turn_id += 1
        was_running = False
        task = self.active_turn_task
        self.active_turn_task = None

        if task is not None and not task.done():
            was_running = True
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                logger.debug("Cancelled task raised on cleanup: %s", exc)

        if send_tts_stop and (self.is_speaking or not only_if_running):
            self.is_speaking = False
            await self.send_json(
                {
                    "type": "tts",
                    "state": "stop",
                    "reason": reason,
                    "session_id": self.session_id,
                }
            )
        return was_running

    def _prepare_wire_frames(self, audio_bytes: bytes, audio_format: str) -> tuple[str, list[bytes]]:
        wire_format = audio_format
        frames: list[bytes] = []

        if self.codec.spec.is_opus and self.client_type != "web_simulator":
            pcm_bytes = audio_bytes
            if audio_format == "mp3":
                converted = self.codec.mp3_to_pcm16(audio_bytes)
                if converted is not None:
                    pcm_bytes = converted
                    wire_format = "opus" if self.codec.opus_available else "pcm16"
            if wire_format in ("opus", "pcm16"):
                frames = self.codec.encode_pcm16_to_frames(pcm_bytes)
            else:
                frames = [audio_bytes[i : i + 4096] for i in range(0, len(audio_bytes), 4096)]
        else:
            chunk_size = 4096 if audio_format == "mp3" else self.codec.spec.pcm_bytes_per_frame
            frames = [audio_bytes[i : i + chunk_size] for i in range(0, len(audio_bytes), chunk_size)]

        return wire_format, frames

    async def stream_tts_pipelined(
        self,
        *,
        sentences: list[str],
        synthesize_fn: Callable[[str], Awaitable[TTSResult]],
        turn_id: int,
        is_broadcast: bool = False,
    ) -> None:
        """
        Sentence-level pipelined TTS streaming:
        - Launches synthesis for all sentences concurrently in background tasks.
        - Streams Sentence 1 immediately upon completion (minimizing TTFA) while Sentences 2..N
          synthesize in parallel.
        - Cleanly cancels all pending synthesis tasks on Barge-in (`abort`) or Instant Sleep.
        """
        if not sentences or turn_id != self.active_turn_id:
            return

        t_start = time.perf_counter()
        synth_tasks: list[asyncio.Task[TTSResult]] = [
            asyncio.create_task(synthesize_fn(sent)) for sent in sentences
        ]
        sent_tts_start = False

        try:
            for idx, (sent_text, task) in enumerate(zip(sentences, synth_tasks)):
                if turn_id != self.active_turn_id:
                    return

                tts_res = await task
                if turn_id != self.active_turn_id:
                    return

                wire_format, frames = self._prepare_wire_frames(tts_res.audio_bytes, tts_res.audio_format)
                sent_bytes = sum(len(f) for f in frames)

                if not sent_tts_start:
                    ttfa_ms = int((time.perf_counter() - t_start) * 1000)
                    self.is_speaking = True
                    sent_tts_start = True
                    logger.info(
                        "TTS pipeline started device=%s client=%s format=%s sentences=%d ttfa_ms=%d first_bytes=%d broadcast=%s",
                        self.device_id,
                        self.client_type,
                        wire_format,
                        len(sentences),
                        ttfa_ms,
                        sent_bytes,
                        is_broadcast,
                    )
                    await self.send_json(
                        {
                            "type": "tts",
                            "state": "start",
                            "audio_format": wire_format,
                            "audio_bytes": sent_bytes,
                            "total_sentences": len(sentences),
                            "ttfa_ms": ttfa_ms,
                            "is_broadcast": is_broadcast,
                            "session_id": self.session_id,
                        }
                    )

                await self.send_json(
                    {
                        "type": "tts",
                        "state": "sentence_start",
                        "sentence_index": idx,
                        "total_sentences": len(sentences),
                        "text": sent_text,
                        "audio_format": wire_format,
                        "audio_bytes": sent_bytes,
                        "is_broadcast": is_broadcast,
                        "session_id": self.session_id,
                    }
                )

                for frame in frames:
                    if turn_id != self.active_turn_id:
                        return
                    await self.send_bytes(frame)
                    await asyncio.sleep(0)

                if turn_id == self.active_turn_id:
                    await self.send_json(
                        {
                            "type": "tts",
                            "state": "sentence_end",
                            "sentence_index": idx,
                            "total_sentences": len(sentences),
                            "session_id": self.session_id,
                        }
                    )

            if sent_tts_start and turn_id == self.active_turn_id:
                self.is_speaking = False
                await self.send_json(
                    {
                        "type": "tts",
                        "state": "stop",
                        "is_broadcast": is_broadcast,
                        "session_id": self.session_id,
                    }
                )
        except asyncio.CancelledError:
            self.is_speaking = False
            raise
        finally:
            for task in synth_tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*synth_tasks, return_exceptions=True)

    async def stream_tts_audio(
        self,
        *,
        text: str,
        audio_bytes: bytes,
        audio_format: str,
        turn_id: int,
        is_broadcast: bool = False,
    ) -> None:
        """Streams a single pre-synthesized TTS buffer with cancellation checkpoints."""
        if turn_id != self.active_turn_id:
            return

        wire_format, frames = self._prepare_wire_frames(audio_bytes, audio_format)

        self.is_speaking = True
        total_bytes = sum(len(f) for f in frames)
        logger.info(
            "TTS streaming to device=%s client=%s format=%s bytes=%d frames=%d broadcast=%s",
            self.device_id,
            self.client_type,
            wire_format,
            total_bytes,
            len(frames),
            is_broadcast,
        )
        await self.send_json(
            {
                "type": "tts",
                "state": "start",
                "audio_format": wire_format,
                "audio_bytes": total_bytes,
                "frame_count": len(frames),
                "is_broadcast": is_broadcast,
                "session_id": self.session_id,
            }
        )
        await self.send_json(
            {
                "type": "tts",
                "state": "sentence_start",
                "text": text,
                "is_broadcast": is_broadcast,
                "session_id": self.session_id,
            }
        )

        try:
            for frame in frames:
                if turn_id != self.active_turn_id:
                    return
                await self.send_bytes(frame)
                await asyncio.sleep(0)  # Yield to allow instant barge-in / sleep preemption
            if turn_id == self.active_turn_id:
                await self.send_json(
                    {
                        "type": "tts",
                        "state": "sentence_end",
                        "session_id": self.session_id,
                    }
                )
                self.is_speaking = False
                await self.send_json(
                    {
                        "type": "tts",
                        "state": "stop",
                        "is_broadcast": is_broadcast,
                        "session_id": self.session_id,
                    }
                )
        except asyncio.CancelledError:
            self.is_speaking = False
            raise

    def create_sentence_tts_streamer(
        self,
        *,
        synthesize_fn: Callable[[str], Awaitable[TTSResult]],
        turn_id: int,
        turn_started_at: float | None = None,
        is_broadcast: bool = False,
    ) -> "SentenceTTSStreamer":
        """Creates an incremental SSE-to-TTS streaming pipeline for ultra-low TTFA."""
        return SentenceTTSStreamer(
            session=self,
            synthesize_fn=synthesize_fn,
            turn_id=turn_id,
            turn_started_at=turn_started_at,
            is_broadcast=is_broadcast,
        )


class SentenceTTSStreamer:
    """
    Incremental sentence-level TTS streamer fed directly by an LLM SSE stream.
    - Immediately spawns TTS synthesis task as soon as Sentence 1 passes Output Guardrail.
    - Streams Sentence 1 audio over WebSocket while Gemini SSE is still generating Sentences 2..N.
    - Cleanly cancels all in-flight TTS tasks on Barge-in (`abort`) or mid-stream Guardrail block.
    """

    def __init__(
        self,
        *,
        session: ActiveDeviceSession,
        synthesize_fn: Callable[[str], Awaitable[TTSResult]],
        turn_id: int,
        turn_started_at: float | None = None,
        is_broadcast: bool = False,
    ) -> None:
        self._session = session
        self._synthesize_fn = synthesize_fn
        self._turn_id = turn_id
        self._turn_started_at = turn_started_at if turn_started_at is not None else time.perf_counter()
        self._is_broadcast = is_broadcast

        self._queue: asyncio.Queue[tuple[int, str, asyncio.Task[TTSResult]] | None] = asyncio.Queue()
        self._tasks: list[asyncio.Task[TTSResult]] = []
        self._sent_count = 0
        self._started = False
        self._closed = False
        self.ttfa_ms: int | None = None
        self._consumer_task: asyncio.Task[None] = asyncio.create_task(self._consume())

    @property
    def sentence_count(self) -> int:
        return self._sent_count

    async def push_sentence(self, sentence: str) -> None:
        cleaned = sentence.strip()
        if not cleaned or self._closed or self._turn_id != self._session.active_turn_id:
            return
        idx = self._sent_count
        self._sent_count += 1
        synth_task = asyncio.create_task(self._synthesize_fn(cleaned))
        self._tasks.append(synth_task)
        await self._queue.put((idx, cleaned, synth_task))

    async def _consume(self) -> None:
        try:
            while True:
                item = await self._queue.get()
                if item is None:
                    break
                idx, sent_text, synth_task = item
                if self._turn_id != self._session.active_turn_id:
                    return

                tts_res = await synth_task
                if self._turn_id != self._session.active_turn_id:
                    return

                wire_format, frames = self._session._prepare_wire_frames(
                    tts_res.audio_bytes, tts_res.audio_format
                )
                sent_bytes = sum(len(f) for f in frames)

                if not self._started:
                    self._started = True
                    self._session.is_speaking = True
                    self.ttfa_ms = int((time.perf_counter() - self._turn_started_at) * 1000)
                    logger.info(
                        "Streaming SSE-TTS started device=%s client=%s format=%s ttfa_ms=%d first_bytes=%d",
                        self._session.device_id,
                        self._session.client_type,
                        wire_format,
                        self.ttfa_ms,
                        sent_bytes,
                    )
                    await self._session.send_json(
                        {
                            "type": "tts",
                            "state": "start",
                            "audio_format": wire_format,
                            "audio_bytes": sent_bytes,
                            "streaming": True,
                            "ttfa_ms": self.ttfa_ms,
                            "is_broadcast": self._is_broadcast,
                            "session_id": self._session.session_id,
                        }
                    )

                await self._session.send_json(
                    {
                        "type": "tts",
                        "state": "sentence_start",
                        "sentence_index": idx,
                        "text": sent_text,
                        "audio_format": wire_format,
                        "audio_bytes": sent_bytes,
                        "is_broadcast": self._is_broadcast,
                        "session_id": self._session.session_id,
                    }
                )

                for frame in frames:
                    if self._turn_id != self._session.active_turn_id:
                        return
                    await self._session.send_bytes(frame)
                    await asyncio.sleep(0)

                if self._turn_id == self._session.active_turn_id:
                    await self._session.send_json(
                        {
                            "type": "tts",
                            "state": "sentence_end",
                            "sentence_index": idx,
                            "session_id": self._session.session_id,
                        }
                    )

            if self._started and self._turn_id == self._session.active_turn_id:
                self._session.is_speaking = False
                await self._session.send_json(
                    {
                        "type": "tts",
                        "state": "stop",
                        "total_sentences": self._sent_count,
                        "is_broadcast": self._is_broadcast,
                        "session_id": self._session.session_id,
                    }
                )
        except asyncio.CancelledError:
            self._session.is_speaking = False
            raise
        finally:
            await self._cancel_pending_synth_tasks()

    async def _cancel_pending_synth_tasks(self) -> None:
        pending = [t for t in self._tasks if not t.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

    async def finish_and_wait(self) -> None:
        if not self._closed:
            self._closed = True
            await self._queue.put(None)
        await self._consumer_task

    async def abort(self) -> None:
        self._closed = True
        if not self._consumer_task.done():
            self._consumer_task.cancel()
            try:
                await self._consumer_task
            except asyncio.CancelledError:
                pass
        await self._cancel_pending_synth_tasks()


class RealtimeHub:
    """
    Central in-process Pub/Sub Hub managing active /ws/device and /ws/parent sessions.
    Enforces strict `user_id` partitioning so parents ONLY ever receive their own family's events.
    """

    def __init__(self) -> None:
        self._devices: dict[UUID, ActiveDeviceSession] = {}
        self._parents: dict[UUID, set[WebSocket]] = defaultdict(set)
        self._parent_locks: dict[WebSocket, asyncio.Lock] = {}

    def register_device(self, session: ActiveDeviceSession) -> None:
        self._devices[session.device_id] = session
        logger.info("Device connected: %s (user=%s)", session.device_id, session.user_id)

    async def unregister_device(self, device_id: UUID) -> ActiveDeviceSession | None:
        session = self._devices.pop(device_id, None)
        if session is not None:
            await session.cancel_active_turn("disconnect", send_tts_stop=False)
            logger.info("Device disconnected: %s", device_id)
        return session

    def get_device(self, device_id: UUID) -> ActiveDeviceSession | None:
        return self._devices.get(device_id)

    def get_user_device(self, user_id: UUID, device_id: UUID) -> ActiveDeviceSession | None:
        """Strictly user-scoped lookup of an online device session."""
        session = self._devices.get(device_id)
        if session is not None and session.user_id == user_id:
            return session
        return None

    def register_parent(self, user_id: UUID, websocket: WebSocket) -> None:
        self._parents[user_id].add(websocket)
        self._parent_locks[websocket] = asyncio.Lock()
        logger.info("Parent monitor connected: user=%s (total=%d)", user_id, len(self._parents[user_id]))

    def unregister_parent(self, user_id: UUID, websocket: WebSocket) -> None:
        if user_id in self._parents:
            self._parents[user_id].discard(websocket)
            if not self._parents[user_id]:
                del self._parents[user_id]
        self._parent_locks.pop(websocket, None)

    async def send_to_parent(self, websocket: WebSocket, event: dict[str, Any]) -> bool:
        """Thread/task-safe locked send to a single parent WebSocket (prevents Concurrent call to send)."""
        lock = self._parent_locks.get(websocket)
        try:
            if lock is not None:
                async with lock:
                    await websocket.send_json(event)
            else:
                await websocket.send_json(event)
            return True
        except Exception:
            return False

    async def broadcast_to_parent(self, user_id: UUID, event: dict[str, Any]) -> int:
        """Delivers a live event ONLY to WebSocket clients authenticated as `user_id`."""
        sockets = list(self._parents.get(user_id, set()))
        if not sockets:
            return 0

        delivered = 0
        dead: list[WebSocket] = []
        for ws in sockets:
            ok = await self.send_to_parent(ws, event)
            if ok:
                delivered += 1
            else:
                dead.append(ws)

        for ws in dead:
            self.unregister_parent(user_id, ws)
        return delivered

    def reset(self) -> None:
        """Clear hub state (used between isolated tests)."""
        self._devices.clear()
        self._parents.clear()
        self._parent_locks.clear()


realtime_hub = RealtimeHub()
