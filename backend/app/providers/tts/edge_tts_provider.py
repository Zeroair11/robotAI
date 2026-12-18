from __future__ import annotations

import asyncio
import logging
import math
import re
import struct
import time
from collections import OrderedDict

import edge_tts
import httpx

from app.providers.base import TTSProvider, TTSResult

logger = logging.getLogger("edubot.tts")

# Adaptive Circuit Breaker: skip hanging Edge-TTS WS for 5 minutes after 403/1006/timeout
_EDGE_TTS_COOLDOWN_SECONDS = 300.0
_EDGE_TTS_TIMEOUT_SECONDS = 3.5
_edge_tts_cooldown_until: float = 0.0

# Shared keep-alive HTTP client for Google TTS fallback (avoids repeated TCP+TLS handshakes)
_google_http_client: httpx.AsyncClient | None = None

# In-memory LRU cache for frequent short child phrases (guardrail redirects, bedtime, greetings)
_TTS_CACHE_MAX_ITEMS = 64
_tts_cache: OrderedDict[tuple[str, str, str], TTSResult] = OrderedDict()


def _get_google_http_client() -> httpx.AsyncClient:
    global _google_http_client
    if _google_http_client is None or _google_http_client.is_closed:
        _google_http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=4.0, read=10.0, write=4.0, pool=4.0),
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _google_http_client


def reset_tts_circuit_breaker() -> None:
    """Helper for tests or diagnostics to reset Edge-TTS cooldown state."""
    global _edge_tts_cooldown_until
    _edge_tts_cooldown_until = 0.0


def split_into_sentences(text: str, *, max_sentence_chars: int = 140) -> list[str]:
    """
    Splits an assistant reply into natural short sentences for sentence-level TTS pipelining.
    Keeping Sentence 1 short minimizes Time-To-First-Audio (TTFA).
    """
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []

    raw_parts = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", cleaned) if s.strip()]
    sentences: list[str] = []
    for part in raw_parts:
        if len(part) <= max_sentence_chars:
            sentences.append(part)
            continue
        # Sub-split long sentences at commas/semicolons
        sub_parts = [p.strip() for p in re.split(r"(?<=[,;:])\s+", part) if p.strip()]
        buf = ""
        for sub in sub_parts:
            if len(sub) > max_sentence_chars:
                if buf:
                    sentences.append(buf)
                    buf = ""
                words = sub.split()
                wbuf = ""
                for w in words:
                    if len(wbuf) + len(w) + 1 <= max_sentence_chars:
                        wbuf = f"{wbuf} {w}".strip()
                    else:
                        if wbuf:
                            sentences.append(wbuf)
                        wbuf = w
                if wbuf:
                    sentences.append(wbuf)
            elif len(buf) + len(sub) + 1 <= max_sentence_chars:
                buf = f"{buf} {sub}".strip()
            else:
                if buf:
                    sentences.append(buf)
                buf = sub
        if buf:
            sentences.append(buf)

    return sentences or [cleaned]


def _generate_fallback_tone_pcm16(duration_ms: int = 360, freq_hz: float = 523.25, sample_rate: int = 16000) -> bytes:
    """Gentle chime PCM16 fallback only when completely offline (no internet)."""
    total_samples = int(sample_rate * duration_ms / 1000)
    buf = bytearray()
    for i in range(total_samples):
        env = max(0.0, 1.0 - (i / total_samples))
        val = int(10000 * env * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        buf.extend(struct.pack("<h", val))
    return bytes(buf)


async def _fetch_google_chunk(client: httpx.AsyncClient, chunk: str, lang: str) -> bytes:
    resp = await client.get(
        "https://translate.google.com/translate_tts",
        params={"ie": "UTF-8", "client": "tw-ob", "tl": lang, "q": chunk},
    )
    if resp.status_code == 200 and resp.content:
        return resp.content
    raise RuntimeError(f"Google TTS HTTP {resp.status_code}")


async def _synthesize_google_tts_mp3(text: str, *, lang: str = "vi") -> bytes:
    """Free secondary HTTP MP3 TTS fallback using keep-alive connection pool & parallel sub-chunks."""
    chunks = split_into_sentences(text, max_sentence_chars=170)
    client = _get_google_http_client()
    if len(chunks) == 1:
        return await _fetch_google_chunk(client, chunks[0], lang)
    results = await asyncio.gather(*(_fetch_google_chunk(client, c, lang) for c in chunks))
    return b"".join(results)


async def _synthesize_edge_tts_mp3(text: str, *, voice: str, rate: str) -> bytes:
    communicate = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    chunks = bytearray()
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio" and chunk.get("data"):
            chunks.extend(chunk["data"])
    return bytes(chunks)


class EdgeTTSProvider(TTSProvider):
    """
    Low-latency free TTS engine with:
      - In-memory LRU phrase cache (0 ms TTFA for repeated child prompts/guardrails)
      - Tier 1: Microsoft Edge-TTS (`edge-tts >= 7.4.x`) guarded by 3.5s timeout + 5m Circuit Breaker
      - Tier 2: Free Google Translate TTS MP3 over keep-alive HTTP pool (~300-600ms/sentence)
      - Tier 3: Offline PCM16 chime fallback (for isolated offline unit tests)
    """

    name = "edge_tts"

    async def synthesize(
        self,
        text: str,
        *,
        voice: str = "vi-VN-HoaiMyNeural",
        rate: str = "-10%",
    ) -> TTSResult:
        global _edge_tts_cooldown_until

        cleaned = re.sub(r"\s+", " ", text).strip()
        if not cleaned:
            return TTSResult(audio_bytes=b"", audio_format="mp3", provider=self.name)

        # 0. Check LRU cache (instant 0ms hit for repeated greetings/guardrail redirects)
        cache_key = (cleaned, voice, rate)
        cached = _tts_cache.get(cache_key)
        if cached is not None:
            _tts_cache.move_to_end(cache_key)
            return cached

        result: TTSResult | None = None
        now = time.monotonic()

        # Tier 1: Microsoft Edge-TTS (skipped immediately when circuit breaker is open)
        if now >= _edge_tts_cooldown_until:
            try:
                mp3_bytes = await asyncio.wait_for(
                    _synthesize_edge_tts_mp3(cleaned, voice=voice, rate=rate),
                    timeout=_EDGE_TTS_TIMEOUT_SECONDS,
                )
                if mp3_bytes:
                    logger.info("Edge-TTS synthesized %d MP3 bytes (voice=%s)", len(mp3_bytes), voice)
                    result = TTSResult(audio_bytes=mp3_bytes, audio_format="mp3", provider=self.name)
            except Exception as exc:
                _edge_tts_cooldown_until = time.monotonic() + _EDGE_TTS_COOLDOWN_SECONDS
                logger.warning(
                    "Edge-TTS failed (%s); opening circuit breaker for %ds and switching to Google TTS fallback.",
                    exc,
                    int(_EDGE_TTS_COOLDOWN_SECONDS),
                )

        # Tier 2: Fast keep-alive Google Translate TTS MP3 fallback
        if result is None:
            lang = "en" if voice.lower().startswith("en-") else "vi"
            try:
                mp3_bytes = await _synthesize_google_tts_mp3(cleaned, lang=lang)
                if mp3_bytes:
                    logger.info("Google TTS fallback synthesized %d MP3 bytes (lang=%s)", len(mp3_bytes), lang)
                    result = TTSResult(audio_bytes=mp3_bytes, audio_format="mp3", provider="google_tts_fallback")
            except Exception as exc:
                logger.warning("Google TTS fallback failed (%s); returning offline PCM16 chime.", exc)

        # Tier 3: Offline synthetic PCM16 fallback
        if result is None:
            result = TTSResult(
                audio_bytes=_generate_fallback_tone_pcm16(),
                audio_format="pcm16",
                provider="offline_chime_fallback",
            )

        # Cache valid spoken MP3 responses (<= 200 chars)
        if result.audio_format == "mp3" and len(cleaned) <= 200:
            _tts_cache[cache_key] = result
            while len(_tts_cache) > _TTS_CACHE_MAX_ITEMS:
                _tts_cache.popitem(last=False)

        return result
