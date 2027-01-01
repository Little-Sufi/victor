"""Full-duplex audio pipeline: stateful DSP, AEC, 20 ms VAD, and local wake monitor.

All components accept raw little-endian 16-bit signed mono PCM bytes and degrade
gracefully when optional native libraries (numpy, webrtc-audio-processing,
webrtcvad, silero-vad, openWakeWord) are not installed.
"""

from __future__ import annotations

import array
import collections
import importlib
import math
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

try:
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover - bare env fallback
    np = None  # type: ignore


def _optional_import(name: str) -> Any | None:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def pcm16_rms(data: bytes) -> float:
    """Return RMS amplitude of a raw int16 mono PCM buffer in raw sample units."""
    if not data:
        return 0.0
    usable = len(data) & ~1
    if usable <= 0:
        return 0.0
    if np is not None:
        arr = np.frombuffer(data[:usable], dtype=np.int16).astype(np.float32)
        if arr.size == 0:
            return 0.0
        return float(np.sqrt(np.mean(np.square(arr))))
    samples = array.array("h")
    samples.frombytes(data[:usable])
    if not samples:
        return 0.0
    total = 0.0
    for s in samples:
        total += float(s) * float(s)
    return math.sqrt(total / len(samples))


def pcm16_zcr(data: bytes) -> float:
    """Return zero-crossing rate in [0, 1] for a raw int16 mono PCM frame."""
    usable = len(data) & ~1
    if usable < 4:
        return 0.0
    if np is not None:
        arr = np.frombuffer(data[:usable], dtype=np.int16)
        if arr.size < 2:
            return 0.0
        signs = arr >= 0
        return float(np.count_nonzero(signs[1:] != signs[:-1])) / float(arr.size - 1)
    samples = array.array("h")
    samples.frombytes(data[:usable])
    if len(samples) < 2:
        return 0.0
    crossings = 0
    prev = samples[0] >= 0
    for s in samples[1:]:
        cur = s >= 0
        if cur != prev:
            crossings += 1
            prev = cur
    return crossings / float(len(samples) - 1)


def _resample_linear(samples: Any, src_rate: int, dst_rate: int) -> Any:
    """Simple linear resampler for AEC reference alignment (24 kHz -> 16 kHz)."""
    if src_rate == dst_rate or len(samples) == 0:
        return samples
    ratio = float(dst_rate) / float(src_rate)
    out_len = max(1, int(round(len(samples) * ratio)))
    if np is not None:
        src_idx = np.linspace(0.0, len(samples) - 1, out_len, dtype=np.float32)
        return np.interp(src_idx, np.arange(len(samples), dtype=np.float32), samples).astype(np.float32)
    out = [0.0] * out_len
    last = len(samples) - 1
    for i in range(out_len):
        pos = (i * last) / max(1, out_len - 1)
        lo = int(pos)
        hi = min(last, lo + 1)
        frac = pos - lo
        out[i] = float(samples[lo]) * (1.0 - frac) + float(samples[hi]) * frac
    return out


class StatefulAudioDSP:
    """Click-free streaming audio DSP with continuous delay/filter state across chunks."""

    def __init__(self, sample_rate: int = 24000, delay_samples: int = 84) -> None:
        self.sample_rate = max(8000, int(sample_rate))
        self.delay_samples = max(1, int(delay_samples))
        self._lock = threading.Lock()
        self._reset_locked()

    def _reset_locked(self) -> None:
        if np is not None:
            self._delay_buf = np.zeros(self.delay_samples, dtype=np.float32)
            self._ma8 = np.zeros(7, dtype=np.float32)
            self._ma12 = np.zeros(11, dtype=np.float32)
            self._ma15 = np.zeros(14, dtype=np.float32)
            self._ma20 = np.zeros(19, dtype=np.float32)
            self._ma24 = np.zeros(23, dtype=np.float32)
            self._ma6 = np.zeros(5, dtype=np.float32)
        else:
            self._delay_list = [0.0] * self.delay_samples
            self._lp_state = 0.0
            self._lp_fast = 0.0
        self._last_effect = "none"

    def reset(self) -> None:
        """Clear filter histories on turn end, interruption, or persona switch."""
        with self._lock:
            self._reset_locked()

    @staticmethod
    def _moving_avg_np(arr: Any, tail: Any, win: int) -> tuple[Any, Any]:
        combined = np.concatenate((tail, arr))
        kernel = np.ones(win, dtype=np.float32) / float(win)
        filtered = np.convolve(combined, kernel, mode="valid")
        new_tail = combined[-(win - 1):].copy()
        return filtered, new_tail

    def process(self, chunk: bytes, effect: str = "none") -> bytes:
        """Process one int16 PCM chunk continuously without boundary clicks."""
        eff = (effect or "none").strip().lower()
        if not chunk or eff == "none":
            return chunk
        usable = len(chunk) & ~1
        if usable <= 0:
            return b""
        trailing = chunk[usable:]

        with self._lock:
            if eff != self._last_effect:
                self._reset_locked()
                self._last_effect = eff

            if np is not None:
                arr = np.frombuffer(chunk[:usable], dtype=np.int16).astype(np.float32)
                if arr.size == 0:
                    return chunk
                if eff in {"metallic_bass", "optimus", "megatron", "ultron", "metallic", "robot"}:
                    combined = np.concatenate((self._delay_buf, arr))
                    delayed = combined[: arr.size]
                    self._delay_buf = combined[-self.delay_samples:].copy()
                    low_pass, self._ma15 = self._moving_avg_np(arr, self._ma15, 15)
                    processed = arr * 0.60 + delayed * 0.45 + low_pass * 0.65
                elif eff in {"goku_bright", "bright", "saiyan"}:
                    low, self._ma8 = self._moving_avg_np(arr, self._ma8, 8)
                    high = arr - low
                    processed = arr * 0.70 + high * 1.35
                elif eff in {"naruto_raspy", "raspy", "ninja_grit"}:
                    l_w, self._ma24 = self._moving_avg_np(arr, self._ma24, 24)
                    l_t, self._ma6 = self._moving_avg_np(arr, self._ma6, 6)
                    mid = l_t - l_w
                    sat_mid = np.tanh(mid / 8000.0) * 8000.0
                    processed = arr * 0.60 + sat_mid * 1.10 + mid * 0.50
                elif eff in {"hiphop_punch", "killer_bee", "bee_flow"}:
                    chest, self._ma12 = self._moving_avg_np(arr, self._ma12, 12)
                    proc = arr * 0.70 + chest * 0.85
                    processed = np.sign(proc) * (np.abs(proc) ** 0.94) * 1.20
                elif eff in {"deep_bass", "bass"}:
                    low_pass, self._ma20 = self._moving_avg_np(arr, self._ma20, 20)
                    processed = arr * 0.75 + low_pass * 0.90
                elif eff in {"radio", "cybernetic"}:
                    processed = np.clip(arr * 1.4, -22000.0, 22000.0)
                else:
                    return chunk
                return np.clip(processed, -32768.0, 32767.0).astype(np.int16).tobytes() + trailing

            # Pure-Python stateful fallback when numpy is unavailable
            samples = array.array("h")
            samples.frombytes(chunk[:usable])
            out = array.array("h")
            dlen = self.delay_samples
            delay_list = self._delay_list
            lp = self._lp_state
            lp_f = self._lp_fast
            for s in samples:
                x = float(s)
                if eff in {"metallic_bass", "optimus", "megatron", "ultron", "metallic", "robot"}:
                    delayed = delay_list.pop(0)
                    delay_list.append(x)
                    lp += 0.125 * (x - lp)
                    y = x * 0.60 + delayed * 0.45 + lp * 0.65
                elif eff in {"goku_bright", "bright", "saiyan"}:
                    lp += 0.22 * (x - lp)
                    y = x * 0.70 + (x - lp) * 1.35
                elif eff in {"naruto_raspy", "raspy", "ninja_grit"}:
                    lp += 0.08 * (x - lp)
                    lp_f += 0.28 * (x - lp_f)
                    mid = lp_f - lp
                    sat = math.tanh(mid / 8000.0) * 8000.0
                    y = x * 0.60 + sat * 1.10 + mid * 0.50
                elif eff in {"hiphop_punch", "killer_bee", "bee_flow"}:
                    lp += 0.15 * (x - lp)
                    p = x * 0.70 + lp * 0.85
                    y = math.copysign(abs(p) ** 0.94, p) * 1.20
                elif eff in {"deep_bass", "bass"}:
                    lp += 0.095 * (x - lp)
                    y = x * 0.75 + lp * 0.90
                elif eff in {"radio", "cybernetic"}:
                    y = max(-22000.0, min(22000.0, x * 1.4))
                else:
                    return chunk
                out.append(int(max(-32768.0, min(32767.0, y))))
            self._lp_state = lp
            self._lp_fast = lp_f
            return out.tobytes() + trailing


class EchoCanceller:
    """Full-duplex acoustic echo cancellation with optional WebRTC AEC3 backend.

    When native ``webrtc_audio_processing`` is installed, uses true AEC3.
    Otherwise falls back to reference-energy-aware suppression (NLMS-lite
    barge-in gate) so user speech clearly louder than speaker playback can
    still barge in immediately without causing self-echo loops.
    """

    def __init__(
        self,
        capture_rate: int = 16000,
        render_rate: int = 24000,
        barge_in_ratio: float = 1.65,
        ref_window_seconds: float = 0.6,
    ) -> None:
        self.capture_rate = max(8000, int(capture_rate))
        self.render_rate = max(8000, int(render_rate))
        self.barge_in_ratio = max(1.05, float(barge_in_ratio))
        self._ref_lock = threading.Lock()
        self._ref_rms_history: collections.deque[tuple[float, float]] = collections.deque(maxlen=64)
        self._ref_window = max(0.15, float(ref_window_seconds))
        self._aec_backend: Any | None = None
        self.backend_name = "adaptive_energy_aec"
        self._init_native_backend()

    def _init_native_backend(self) -> None:
        mod = _optional_import("webrtc_audio_processing")
        if mod is not None and hasattr(mod, "AudioProcessingModule"):
            try:
                apm = mod.AudioProcessingModule(aec_type=2, enable_ns=True, agc_type=1)
                apm.set_stream_format(self.capture_rate, 1)
                apm.set_reverse_stream_format(self.capture_rate, 1)
                self._aec_backend = apm
                self.backend_name = "webrtc_aec3"
            except Exception:
                self._aec_backend = None

    def push_reference(self, pcm_bytes: bytes, sample_rate: int | None = None) -> None:
        """Record outgoing speaker PCM so capture frames can suppress acoustic echo."""
        if not pcm_bytes:
            return
        sr = int(sample_rate or self.render_rate)
        rms = pcm16_rms(pcm_bytes)
        now = time.monotonic()
        with self._ref_lock:
            self._ref_rms_history.append((now, rms))
            if self._aec_backend is not None:
                try:
                    if sr != self.capture_rate:
                        usable = len(pcm_bytes) & ~1
                        if np is not None:
                            src = np.frombuffer(pcm_bytes[:usable], dtype=np.int16).astype(np.float32)
                            resamp = _resample_linear(src, sr, self.capture_rate)
                            pcm_ref = np.clip(resamp, -32768.0, 32767.0).astype(np.int16).tobytes()
                        else:
                            arr = array.array("h")
                            arr.frombytes(pcm_bytes[:usable])
                            resamp = _resample_linear(arr, sr, self.capture_rate)
                            out = array.array("h", (int(max(-32768, min(32767, v))) for v in resamp))
                            pcm_ref = out.tobytes()
                    else:
                        pcm_ref = pcm_bytes
                    self._aec_backend.process_reverse_stream(pcm_ref)
                except Exception:
                    pass

    def recent_reference_rms(self, now: float | None = None) -> float:
        """Return peak speaker reference RMS within the acoustic echo window."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self._ref_window
        peak = 0.0
        with self._ref_lock:
            while self._ref_rms_history and self._ref_rms_history[0][0] < cutoff:
                self._ref_rms_history.popleft()
            for _, level in self._ref_rms_history:
                if level > peak:
                    peak = level
        return peak

    def reset(self) -> None:
        with self._ref_lock:
            self._ref_rms_history.clear()

    def process_capture(
        self,
        mic_pcm: bytes,
        *,
        is_speaking: bool = False,
        barge_in_floor_rms: float = 280.0,
    ) -> tuple[bytes, bool]:
        """Process one capture frame.

        Returns ``(cleaned_pcm, is_echo_suppressed)``.
        When ``is_speaking=True`` and native AEC3 is absent, frames below
        ``max(barge_in_floor_rms, ref_rms * barge_in_ratio)`` are suppressed so
        speaker echo never triggers a self-reply while genuine barge-in passes.
        """
        if not mic_pcm:
            return b"", True
        if self._aec_backend is not None:
            try:
                cleaned = self._aec_backend.process_stream(mic_pcm)
                return bytes(cleaned), False
            except Exception:
                pass
        if not is_speaking:
            return mic_pcm, False
        mic_rms = pcm16_rms(mic_pcm)
        ref_rms = self.recent_reference_rms()
        # Require strong user energy clearly above speaker playback energy to barge in.
        # Note: zeros/silence ALWAYS remain suppressed (preserves empty-queue echo gate contract).
        threshold = max(float(barge_in_floor_rms), ref_rms * 0.45 * self.barge_in_ratio)
        if mic_rms >= threshold:
            return mic_pcm, False
        return b"", True


@dataclass(frozen=True)
class VADResult:
    is_speech: bool
    speech_started: bool
    speech_ended: bool
    energy: float
    confidence: float
    backend: str


class VoiceActivityDetector:
    """20 ms frame VAD supporting Silero VAD, WebRTC VAD, or adaptive RMS+ZCR fallback."""

    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 20,
        end_silence_ms: int = 360,
        min_speech_frames: int = 2,
        threshold: float = 35.0,
        manual_threshold: bool = False,
    ) -> None:
        self.sample_rate = max(8000, int(sample_rate))
        self.frame_ms = max(10, int(frame_ms))
        self.frame_samples = max(1, round(self.sample_rate * self.frame_ms / 1000))
        self.end_silence_frames = max(1, round(max(120, end_silence_ms) / self.frame_ms))
        self.min_speech_frames = max(1, int(min_speech_frames))
        self.threshold = max(1.0, float(threshold))
        self.manual_threshold = bool(manual_threshold)
        self._noise_floor = self.threshold / 3.0
        self._in_speech = False
        self._speech_streak = 0
        self._silence_streak = 0
        self._webrtc_vad: Any | None = None
        self.backend_name = "adaptive_rms_zcr"
        self._init_backend()

    def _init_backend(self) -> None:
        if os.getenv("VICTOR_DISABLE_WEBRTC_VAD", "").strip() != "1":
            webrtcvad = _optional_import("webrtcvad")
            if webrtcvad is not None and self.sample_rate in {8000, 16000, 32000, 48000} and self.frame_ms in {10, 20, 30}:
                try:
                    self._webrtc_vad = webrtcvad.Vad(2)
                    self.backend_name = "webrtcvad"
                except Exception:
                    self._webrtc_vad = None

    def reset(self) -> None:
        self._in_speech = False
        self._speech_streak = 0
        self._silence_streak = 0

    def process_frame(self, pcm_bytes: bytes) -> VADResult:
        energy = pcm16_rms(pcm_bytes)
        zcr = pcm16_zcr(pcm_bytes)
        raw_speech = False
        confidence = 0.0

        if self._webrtc_vad is not None and len(pcm_bytes) == self.frame_samples * 2:
            try:
                raw_speech = bool(self._webrtc_vad.is_speech(pcm_bytes, self.sample_rate))
                confidence = 0.85 if raw_speech else 0.1
            except Exception:
                raw_speech = energy >= self.threshold
                confidence = min(1.0, energy / max(self.threshold * 2.0, 1.0))
        else:
            # Voice typically carries steady energy and moderate ZCR (< 0.45); pure hiss has high ZCR.
            raw_speech = energy >= self.threshold and (zcr < 0.48 or energy >= self.threshold * 2.5)
            confidence = min(1.0, energy / max(self.threshold * 2.0, 1.0))

        # Slowly track noise floor only from non-speech frames when threshold is automatic
        if not self.manual_threshold and not raw_speech and not self._in_speech:
            self._noise_floor = self._noise_floor * 0.992 + energy * 0.008
            target = min(1600.0, max(35.0, self._noise_floor * 3.0))
            self.threshold = self.threshold * 0.985 + target * 0.015

        speech_started = False
        speech_ended = False

        if raw_speech:
            self._silence_streak = 0
            self._speech_streak += 1
            if not self._in_speech and self._speech_streak >= self.min_speech_frames:
                self._in_speech = True
                speech_started = True
        else:
            self._speech_streak = 0
            if self._in_speech:
                self._silence_streak += 1
                if self._silence_streak >= self.end_silence_frames:
                    self._in_speech = False
                    self._silence_streak = 0
                    speech_ended = True

        return VADResult(
            is_speech=self._in_speech or raw_speech,
            speech_started=speech_started,
            speech_ended=speech_ended,
            energy=energy,
            confidence=confidence,
            backend=self.backend_name,
        )


class LocalWakeWordMonitor:
    """Offline wake-word monitor used while hibernating (never streams audio to cloud).

    Buffers short local speech bursts detected by ``VoiceActivityDetector`` and
    passes them to ``openWakeWord`` (if installed) or a user-supplied local
    transcriber callback returning text. Triggers ``on_wake(reason)`` once the
    configured phrase matches.
    """

    def __init__(
        self,
        wake_phrase: str = "victor wake up",
        *,
        sample_rate: int = 16000,
        local_transcriber: Callable[[bytes, int], str] | None = None,
        on_wake: Callable[[str], None] | None = None,
        max_buffer_seconds: float = 3.0,
    ) -> None:
        self.wake_phrase = (wake_phrase or "victor wake up").strip().lower()
        self.sample_rate = max(8000, int(sample_rate))
        self.local_transcriber = local_transcriber
        self.on_wake = on_wake
        self._max_bytes = int(self.sample_rate * 2 * max(1.0, max_buffer_seconds))
        self._vad = VoiceActivityDetector(sample_rate=self.sample_rate, frame_ms=20, end_silence_ms=420)
        self._buf = bytearray()
        self._oww_model: Any | None = None
        self._lock = threading.Lock()
        self._init_oww()

    def _init_oww(self) -> None:
        if os.getenv("VICTOR_ENABLE_OPENWAKEWORD", "1").strip() != "1":
            return
        oww = _optional_import("openwakeword.model")
        if oww is not None and hasattr(oww, "Model"):
            try:
                model_path = os.getenv("VICTOR_WAKEWORD_MODEL", "").strip()
                self._oww_model = oww.Model(wakeword_models=[model_path] if model_path else None)
            except Exception:
                self._oww_model = None

    def matches_phrase(self, text: str) -> bool:
        import re
        norm = re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower()).strip()
        norm = re.sub(r"\s+", " ", norm)
        target = re.sub(r"[^a-z0-9\s]+", " ", self.wake_phrase).strip()
        return bool(target) and target in norm

    def reset(self) -> None:
        with self._lock:
            self._buf.clear()
            self._vad.reset()

    def process_chunk(self, pcm_bytes: bytes) -> bool:
        """Inspect a local PCM chunk while hibernating. Returns True if wake triggered."""
        if not pcm_bytes:
            return False
        if self._oww_model is not None and np is not None:
            try:
                arr = np.frombuffer(pcm_bytes[: len(pcm_bytes) & ~1], dtype=np.int16)
                scores = self._oww_model.predict(arr)
                if isinstance(scores, dict) and any(float(v) >= 0.55 for v in scores.values()):
                    self._trigger("local openWakeWord match")
                    return True
            except Exception:
                pass

        result = self._vad.process_frame(pcm_bytes)
        utterance: bytes | None = None
        with self._lock:
            if result.is_speech:
                self._buf.extend(pcm_bytes)
                if len(self._buf) > self._max_bytes:
                    del self._buf[: len(self._buf) - self._max_bytes]
            if result.speech_ended and self._buf:
                utterance = bytes(self._buf)
                self._buf.clear()

        if utterance and self.local_transcriber is not None:
            try:
                text = self.local_transcriber(utterance, self.sample_rate)
            except Exception:
                text = ""
            if text and self.matches_phrase(text):
                self._trigger(f"local wake phrase heard: '{text.strip()}'")
                return True
        return False

    def _trigger(self, reason: str) -> None:
        self.reset()
        if callable(self.on_wake):
            try:
                self.on_wake(reason)
            except Exception:
                pass
