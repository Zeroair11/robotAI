from __future__ import annotations

import io
import logging
import shutil
import subprocess
import wave
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Optional native libopus binding (present in Docker Linux image, may be absent on Windows host)
try:
    import opuslib  # type: ignore[import-not-found]

    HAS_OPUSLIB = True
except Exception:
    opuslib = None
    HAS_OPUSLIB = False


@dataclass
class AudioFormatSpec:
    format: str = "opus"  # "opus" | "pcm" | "pcm16"
    sample_rate: int = 16000
    channels: int = 1
    frame_duration_ms: int = 60

    @property
    def samples_per_frame(self) -> int:
        return int(self.sample_rate * self.frame_duration_ms / 1000)

    @property
    def pcm_bytes_per_frame(self) -> int:
        return self.samples_per_frame * self.channels * 2  # 16-bit signed LE

    @property
    def is_opus(self) -> bool:
        return self.format.lower() == "opus"


class AudioCodec:
    """
    Cross-platform audio codec layer:
    - Handles Opus (60ms, 16kHz mono) cleanly when libopus is present (Docker/Linux/ESP32).
    - Handles PCM16 (`pcm`/`pcm16`) natively with zero native dependencies (Web Simulator & pytest).
    - Never crashes on Windows hosts lacking libopus DLLs.
    """

    def __init__(self, spec: AudioFormatSpec | None = None) -> None:
        self.spec = spec or AudioFormatSpec()
        self._decoder = None
        self._encoder = None
        if self.spec.is_opus and HAS_OPUSLIB:
            try:
                self._decoder = opuslib.Decoder(self.spec.sample_rate, self.spec.channels)
                self._encoder = opuslib.Encoder(
                    self.spec.sample_rate,
                    self.spec.channels,
                    opuslib.APPLICATION_VOIP,
                )
                try:
                    self._encoder.bitrate = 24000
                except Exception:
                    pass
                logger.info(
                    "Initialized native libopus codec (%dHz, %dch, %dms)",
                    self.spec.sample_rate,
                    self.spec.channels,
                    self.spec.frame_duration_ms,
                )
            except Exception as exc:
                logger.warning("Failed to initialize opuslib codec (%s); falling back to passthrough.", exc)
                self._decoder = None
                self._encoder = None

    @property
    def opus_available(self) -> bool:
        return self._decoder is not None and self._encoder is not None

    def decode_frame_to_pcm16(self, frame: bytes) -> bytes:
        """Convert one incoming WebSocket binary frame (Opus or PCM16) to raw 16-bit LE PCM."""
        if not frame:
            return b""
        if not self.spec.is_opus:
            # Ensure even byte length for int16 PCM
            return frame[: len(frame) - (len(frame) % 2)]

        if self._decoder is not None:
            try:
                return self._decoder.decode(frame, self.spec.samples_per_frame)
            except Exception as exc:
                logger.debug("Opus decode fallback (%s); treating frame as silence/raw.", exc)
                return b"\x00" * self.spec.pcm_bytes_per_frame

        # Graceful fallback on Windows host without libopus DLL:
        # If the frame looks like PCM16 of expected size, pass through; otherwise return silence frame.
        if len(frame) == self.spec.pcm_bytes_per_frame:
            return frame
        return b"\x00" * self.spec.pcm_bytes_per_frame

    def encode_pcm16_to_frames(self, pcm_bytes: bytes) -> list[bytes]:
        """Slice raw 16kHz mono PCM16 bytes into 60ms frames (Opus if negotiated & available, else PCM)."""
        frame_len = self.spec.pcm_bytes_per_frame
        if not pcm_bytes:
            return []

        frames: list[bytes] = []
        for offset in range(0, len(pcm_bytes), frame_len):
            chunk = pcm_bytes[offset : offset + frame_len]
            if len(chunk) < frame_len:
                chunk = chunk + (b"\x00" * (frame_len - len(chunk)))
            if self.spec.is_opus and self._encoder is not None:
                try:
                    frames.append(self._encoder.encode(chunk, self.spec.samples_per_frame))
                except Exception:
                    frames.append(chunk)
            else:
                frames.append(chunk)
        return frames

    def pcm16_to_wav(self, pcm_bytes: bytes) -> bytes:
        """Wrap raw 16kHz mono PCM16 into an in-memory RIFF WAV container for Cloud ASR/Gemini Audio."""
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(self.spec.channels)
            wf.setsampwidth(2)
            wf.setframerate(self.spec.sample_rate)
            wf.writeframes(pcm_bytes)
        return buf.getvalue()

    def mp3_to_pcm16(self, mp3_bytes: bytes) -> bytes | None:
        """Decode MP3 bytes (from Edge-TTS / ElevenLabs / OpenAI) into 16kHz mono PCM16 via ffmpeg."""
        if not mp3_bytes:
            return b""
        ffmpeg_bin = shutil.which("ffmpeg")
        if not ffmpeg_bin:
            return None
        try:
            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    "pipe:0",
                    "-f",
                    "s16le",
                    "-acodec",
                    "pcm_s16le",
                    "-ac",
                    str(self.spec.channels),
                    "-ar",
                    str(self.spec.sample_rate),
                    "pipe:1",
                ],
                input=mp3_bytes,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                return proc.stdout
        except Exception as exc:
            logger.warning("ffmpeg MP3->PCM16 decode failed: %s", exc)
        return None
