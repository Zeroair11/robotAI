from __future__ import annotations

import math
import struct
from datetime import datetime, timezone

import pytest

from app.education.guardrails import EducationGuardrails, check_quota_and_quiet_hours, is_in_quiet_hours
from app.education.modes import EDUCATION_MODES
from app.education.pedagogy import build_education_system_prompt
from app.providers.vad.codec import AudioCodec, AudioFormatSpec
from app.providers.vad.silero_vad import SileroVADDetector


def _make_sine_pcm16(duration_ms: int, freq_hz: float = 440.0, amplitude: int = 12000, sr: int = 16000) -> bytes:
    n = int(sr * duration_ms / 1000)
    buf = bytearray()
    for i in range(n):
        val = int(amplitude * math.sin(2.0 * math.pi * freq_hz * i / sr))
        buf.extend(struct.pack("<h", val))
    return bytes(buf)


def _make_silence_pcm16(duration_ms: int, sr: int = 16000) -> bytes:
    return b"\x00" * (int(sr * duration_ms / 1000) * 2)


def test_audio_codec_handles_pcm_and_opus_without_crashing() -> None:
    pcm_codec = AudioCodec(AudioFormatSpec(format="pcm", sample_rate=16000, channels=1, frame_duration_ms=60))
    frame = _make_sine_pcm16(60)
    assert len(frame) == 1920
    decoded = pcm_codec.decode_frame_to_pcm16(frame)
    assert decoded == frame
    encoded_frames = pcm_codec.encode_pcm16_to_frames(frame * 2)
    assert len(encoded_frames) == 2
    wav = pcm_codec.pcm16_to_wav(frame)
    assert wav[:4] == b"RIFF" and b"WAVE" in wav[:16]

    # Opus spec must never crash on Windows hosts even if libopus DLL is absent
    opus_codec = AudioCodec(AudioFormatSpec(format="opus", sample_rate=16000, channels=1, frame_duration_ms=60))
    out = opus_codec.decode_frame_to_pcm16(b"\x01\x02\x03\x04")
    assert len(out) == 1920
    frames = opus_codec.encode_pcm16_to_frames(frame)
    assert len(frames) == 1


def test_opus_60ms_encode_decode_roundtrip() -> None:
    """Verifies 60ms 16kHz mono Opus encode->decode roundtrip when libopus is available (Docker/Linux),
    and graceful PCM16 fallback when libopus DLL is absent (Windows host)."""
    opus_codec = AudioCodec(AudioFormatSpec(format="opus", sample_rate=16000, channels=1, frame_duration_ms=60))
    raw_pcm = _make_sine_pcm16(60, freq_hz=440.0, amplitude=14000)
    assert len(raw_pcm) == 1920

    encoded_frames = opus_codec.encode_pcm16_to_frames(raw_pcm)
    assert len(encoded_frames) == 1
    packet = encoded_frames[0]

    if opus_codec.opus_available:
        # Real Opus compression must shrink 1920 bytes PCM16 to a compact packet (< 400 bytes @ 24kbps)
        assert 10 < len(packet) < 400
        decoded_pcm = opus_codec.decode_frame_to_pcm16(packet)
        assert len(decoded_pcm) == 1920
        # Decoded waveform must retain real signal energy (non-silent)
        samples = struct.unpack("<960h", decoded_pcm)
        peak = max(abs(s) for s in samples)
        assert peak > 1000
    else:
        # Graceful passthrough fallback on Windows host lacking libopus DLL
        assert len(packet) == 1920
        assert opus_codec.decode_frame_to_pcm16(packet) == raw_pcm


def test_silero_vad_age_presets_and_silence_timeouts() -> None:
    # Verify age presets and utterance silence timeout state machine (energy fallback mode)
    vad_2_3 = SileroVADDetector(age_group="2-3", model_path="")
    vad_4_5 = SileroVADDetector(age_group="4-5", model_path="")
    vad_6_7 = SileroVADDetector(age_group="6-7", model_path="")

    assert vad_2_3.using_onnx is False
    assert vad_2_3.preset.silence_timeout_ms == 1800
    assert vad_4_5.preset.silence_timeout_ms == 1400
    assert vad_6_7.preset.silence_timeout_ms == 1000

    # Feed 360ms speech then silence frames to age 6-7 (timeout = 1000ms)
    speech_frame = _make_sine_pcm16(60, freq_hz=350.0, amplitude=14000)
    silence_frame = _make_silence_pcm16(60)

    started = False
    for _ in range(6):
        d = vad_6_7.process_pcm16(speech_frame)
        assert d.is_speech is True
        if d.speech_started:
            started = True
    assert started is True

    # 10 frames of silence (600ms < 1000ms) should NOT end utterance yet
    for _ in range(10):
        d = vad_6_7.process_pcm16(silence_frame)
        assert d.utterance_ended is False

    # 8 more frames (total 1080ms >= 1000ms) must trigger utterance_ended
    ended = False
    utterance_bytes = b""
    for _ in range(8):
        d = vad_6_7.process_pcm16(silence_frame)
        if d.utterance_ended:
            ended = True
            utterance_bytes = d.utterance_pcm or b""
            break
    assert ended is True
    assert len(utterance_bytes) > 0


def test_silero_vad_onnx_real_model_inference() -> None:
    """Verifies real Silero VAD v5 ONNX Runtime inference when silero_vad.onnx is downloaded."""
    vad = SileroVADDetector(age_group="4-5")
    assert vad.using_onnx is True

    silence = _make_silence_pcm16(60)
    d_sil = vad.process_pcm16(silence)
    assert 0.0 <= d_sil.probability < 0.1
    assert d_sil.is_speech is False

    # Multi-harmonic voiced-like waveform runs cleanly through ONNX session without error
    voiced = _make_sine_pcm16(60, freq_hz=280.0, amplitude=12000)
    d_sig = vad.process_pcm16(voiced)
    assert 0.0 <= d_sig.probability <= 1.0
    assert d_sig.probability > d_sil.probability


def test_guardrails_safety_pii_mood_and_quiet_hours() -> None:
    # 1. Horror/scary content strictly blocked
    horror = EducationGuardrails.check_input("Kể chuyện con ma kinh dị đi robot ơi")
    assert horror.allowed is False
    assert horror.safety_flag is True
    assert horror.safety_reason == "horror_scary"
    assert horror.needs_parent_alert is True
    assert horror.alert_type == "safety_flag"

    # 2. Violence & custom parent blocked keywords blocked
    violence = EducationGuardrails.check_input("Chơi trò đánh nhau bắn chết đi")
    assert violence.allowed is False
    assert violence.safety_reason == "violence"

    custom = EducationGuardrails.check_input(
        "Con muốn xem skibidi", custom_blocked_keywords=["skibidi"]
    )
    assert custom.allowed is False
    assert custom.safety_reason == "parent_blocked_keyword:skibidi"

    # 3. PII Masking (VN phone, email, home address, school name)
    pii_in = (
        "Mẹ con có số 0912 345 678, email mebong@gmail.com, "
        "nhà ở số nhà 25 đường Lê Lợi, con học trường mầm non Hoa Sen."
    )
    pii_res = EducationGuardrails.check_input(pii_in)
    assert pii_res.allowed is True
    assert "0912" not in pii_res.masked_text
    assert "mebong@gmail.com" not in pii_res.masked_text
    assert "Lê Lợi" not in pii_res.masked_text
    assert "Hoa Sen" not in pii_res.masked_text
    assert "[ĐÃ ẨN SĐT]" in pii_res.masked_text
    assert "[ĐÃ ẨN EMAIL]" in pii_res.masked_text
    assert "[ĐÃ ẨN ĐỊA CHỈ]" in pii_res.masked_text
    assert "[ĐÃ ẨN TRƯỜNG HỌC]" in pii_res.masked_text

    # 4. Negative mood triggers parent alert while allowing comforting response
    sad = EducationGuardrails.check_input("Hôm nay con buồn quá, không ai chơi với con")
    assert sad.allowed is True
    assert sad.mood_tag == "sad"
    assert sad.needs_parent_alert is True
    assert sad.alert_type == "negative_mood"

    # 5. Output guardrail strips markdown & catches unsafe output
    out_clean = EducationGuardrails.sanitize_output("**Chào bé!** Bạn *Thỏ* rất vui gặp bé.")
    assert out_clean.allowed is True
    assert "*" not in out_clean.masked_text

    out_bad = EducationGuardrails.sanitize_output("Chuyện có con ma ám trong rừng tối.")
    assert out_bad.allowed is False
    assert out_bad.safety_flag is True

    # 6. Quiet hours (overnight 21:00 -> 07:00 UTC+7) & Daily Quota
    qh = {"enabled": True, "start": "21:00", "end": "07:00", "timezone": "UTC"}
    assert is_in_quiet_hours(qh, now=datetime(2026, 12, 9, 22, 30, tzinfo=timezone.utc)) is True
    assert is_in_quiet_hours(qh, now=datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)) is False

    q_quiet = check_quota_and_quiet_hours(
        used_minutes=5,
        daily_limit_minutes=30,
        quiet_hours=qh,
        child_name="Bé Bống",
        now=datetime(2026, 12, 9, 22, 0, tzinfo=timezone.utc),
    )
    assert q_quiet.allowed is False
    assert q_quiet.reason == "quiet_hours"

    q_limit = check_quota_and_quiet_hours(
        used_minutes=30,
        daily_limit_minutes=30,
        quiet_hours={"enabled": False},
        child_name="Bé Bống",
    )
    assert q_limit.allowed is False
    assert q_limit.reason == "quota_reached"


def test_pedagogy_covers_all_age_groups_and_five_modes() -> None:
    assert set(EDUCATION_MODES.keys()) == {"storyteller", "wordplay", "curiosity", "miniquiz", "goodhabits"}
    for age, age_group in ((2, "2-3"), (4, "4-5"), (7, "6-7")):
        for mode_id in EDUCATION_MODES:
            prompt = build_education_system_prompt(
                child_name="Bé Bống",
                age=age,
                age_group=age_group,
                mode=mode_id,
                interests=["khủng long"],
                recent_vocabulary=["Cat"],
            )
            assert "Bé Bống" in prompt
            assert age_group in prompt
