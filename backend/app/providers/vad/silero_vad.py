from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from app.core.config import VADPreset, get_settings

logger = logging.getLogger(__name__)

try:
    import onnxruntime as ort  # type: ignore[import-not-found]

    HAS_ONNXRUNTIME = True
except Exception:
    ort = None
    HAS_ONNXRUNTIME = False


@dataclass
class VADDecision:
    is_speech: bool
    probability: float
    speech_started: bool = False
    utterance_ended: bool = False
    utterance_pcm: bytes | None = None


class SileroVADDetector:
    """
    Voice Activity Detector optimized for children ages 2-7.
    - Loads Silero VAD ONNX model when onnxruntime + model file exist.
    - Uses calibrated RMS + ZCR spectral speech probability fallback otherwise.
    - Reads age-specific `silence_timeout_ms` (1800ms / 1400ms / 1000ms) from Unified Config.
    """

    def __init__(
        self,
        *,
        age_group: str = "4-5",
        sample_rate: int = 16000,
        frame_duration_ms: int = 60,
        model_path: str | None = None,
    ) -> None:
        settings = get_settings()
        self.preset: VADPreset = settings.system.vad_presets.for_age_group(age_group)
        self.age_group = age_group
        self.sample_rate = sample_rate
        self.frame_duration_ms = frame_duration_ms

        self._session = None
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, 64), dtype=np.float32)
        self._try_load_onnx(model_path)

        # Utterance accumulator state
        self._buffer = bytearray()
        self._in_speech = False
        self._speech_ms = 0
        self._silence_ms = 0
        self._total_ms = 0

    def _try_load_onnx(self, explicit_path: str | None) -> None:
        if not HAS_ONNXRUNTIME or explicit_path == "":
            return
        backend_models_path = str(Path(__file__).resolve().parents[3] / "models" / "silero_vad.onnx")
        candidates = [
            explicit_path,
            os.getenv("SILERO_VAD_MODEL_PATH"),
            backend_models_path,
            "/app/models/silero_vad.onnx",
            str(Path(__file__).resolve().parent / "silero_vad.onnx"),
        ]
        for candidate in candidates:
            if candidate and Path(candidate).exists():
                try:
                    opts = ort.SessionOptions()
                    opts.intra_op_num_threads = 1
                    opts.inter_op_num_threads = 1
                    self._session = ort.InferenceSession(
                        candidate, sess_options=opts, providers=["CPUExecutionProvider"]
                    )
                    logger.info("Loaded Silero VAD ONNX model from %s", candidate)
                    return
                except Exception as exc:
                    logger.warning("Could not initialize Silero ONNX model (%s); using energy VAD.", exc)

    @property
    def using_onnx(self) -> bool:
        return self._session is not None

    def reset(self) -> None:
        self._buffer.clear()
        self._in_speech = False
        self._speech_ms = 0
        self._silence_ms = 0
        self._total_ms = 0
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, 64), dtype=np.float32)

    def _compute_speech_prob(self, pcm16: bytes) -> float:
        if len(pcm16) < 2:
            return 0.0
        samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size == 0:
            return 0.0

        if self._session is not None:
            try:
                # Silero VAD v5 expects 512-sample chunks at 16kHz
                probs: list[float] = []
                chunk_size = 512
                for idx in range(0, len(samples), chunk_size):
                    chunk = samples[idx : idx + chunk_size]
                    if len(chunk) < chunk_size:
                        chunk = np.pad(chunk, (0, chunk_size - len(chunk)))
                    inp = np.concatenate([self._context, chunk[np.newaxis, :]], axis=1)
                    ort_inputs = {
                        "input": inp.astype(np.float32),
                        "state": self._state,
                        "sr": np.array(self.sample_rate, dtype=np.int64),
                    }
                    out, new_state = self._session.run(None, ort_inputs)
                    self._state = new_state
                    self._context = chunk[-64:][np.newaxis, :]
                    probs.append(float(out.squeeze()))
                return max(probs) if probs else 0.0
            except Exception as exc:
                logger.debug("Silero ONNX inference fallback to energy VAD: %s", exc)

        # Calibrated RMS energy + speech-band ZCR fallback
        rms = float(np.sqrt(np.mean(samples * samples)))
        zcr = float(np.mean(np.abs(np.diff(np.signbit(samples).astype(np.float32)))))
        # Typical child speech RMS >= 0.02, ZCR in [0.01, 0.45]
        energy_score = min(1.0, rms / 0.04)
        zcr_factor = 1.0 if 0.005 <= zcr <= 0.50 else 0.4
        return round(min(1.0, energy_score * zcr_factor), 4)

    def process_pcm16(self, pcm16: bytes) -> VADDecision:
        if not pcm16:
            return VADDecision(is_speech=False, probability=0.0)

        frame_ms = max(
            1,
            int(round((len(pcm16) / 2) / self.sample_rate * 1000.0)),
        )
        prob = self._compute_speech_prob(pcm16)
        is_speech = prob >= self.preset.speech_threshold
        speech_started = False

        if is_speech:
            if not self._in_speech:
                self._in_speech = True
                speech_started = True
            self._speech_ms += frame_ms
            self._silence_ms = 0
            self._total_ms += frame_ms
            self._buffer.extend(pcm16)
        elif self._in_speech:
            self._silence_ms += frame_ms
            self._total_ms += frame_ms
            self._buffer.extend(pcm16)

            reached_silence = (
                self._speech_ms >= self.preset.min_speech_ms
                and self._silence_ms >= self.preset.silence_timeout_ms
            )
            reached_max = self._total_ms >= self.preset.max_utterance_ms

            if reached_silence or reached_max:
                utterance = bytes(self._buffer)
                self.reset()
                return VADDecision(
                    is_speech=False,
                    probability=prob,
                    speech_started=False,
                    utterance_ended=True,
                    utterance_pcm=utterance,
                )

        if self._in_speech and self._total_ms >= self.preset.max_utterance_ms:
            utterance = bytes(self._buffer)
            self.reset()
            return VADDecision(
                is_speech=is_speech,
                probability=prob,
                speech_started=speech_started,
                utterance_ended=True,
                utterance_pcm=utterance,
            )

        return VADDecision(
            is_speech=is_speech,
            probability=prob,
            speech_started=speech_started,
            utterance_ended=False,
        )

    def flush(self) -> bytes | None:
        """Manually finish utterance (e.g. when child releases PTT button / listen stop)."""
        if not self._buffer:
            return None
        utterance = bytes(self._buffer)
        self.reset()
        return utterance
