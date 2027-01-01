"""Optional local microphone input and VAD for text-provider conversations.

Audio capture and transcription are intentionally separate worker stages:
the sounddevice callback only copies a frame into a bounded queue.  VAD and
faster-whisper never run in the callback.  The recognizer is loaded only when
the first complete utterance needs transcription, unless explicit background
preload is configured.
"""

from __future__ import annotations

import importlib
import math
import os
import queue
import threading
import time
from collections import deque
from typing import Any, Callable

import numpy as np


class SpeechInputError(RuntimeError):
    """Base exception for microphone input failures."""


class SpeechInputUnavailable(SpeechInputError):
    """Raised when sounddevice or a configured recognizer cannot be used."""


StatusCallback = Callable[[str], None]
ErrorCallback = Callable[[Exception], None]
TextCallback = Callable[[str], None]
SuppressionCallback = Callable[[], bool]

DEFAULT_MIC_RMS_THRESHOLD = 0.0025
MIN_ADAPTIVE_THRESHOLD = 0.0008
MAX_ADAPTIVE_THRESHOLD = 0.03
NOISE_FLOOR_INITIAL = 0.00035
MIN_NOISE_FLOOR = 0.00005
MAX_NOISE_FLOOR = 0.01
NOISE_FLOOR_ADAPT_RATE = 0.04
NOISE_THRESHOLD_MULTIPLIER = 2.8
NOISE_THRESHOLD_MARGIN = 0.0003


def _import_optional(name: str) -> Any | None:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


_PHANTOM_STT = {
    "thank you", "thanks for watching", "subscribe", "mbc", "amara org",
    "blank audio", "music", "you",
}


def _is_phantom_stt(text: str) -> bool:
    import re
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", (text or "").lower()).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return not cleaned or cleaned in _PHANTOM_STT


class LocalSpeechInput:
    """16 kHz microphone capture with adaptive pre-roll/VAD boundaries.

    Quiet non-speech frames slowly calibrate a bounded RMS noise floor.  Set
    ``VICTOR_STT_RMS_THRESHOLD`` (or pass ``silence_threshold``) to use a hard
    normalized cutoff instead. Gemini's raw ``VICTOR_MIC_RMS_THRESHOLD`` is
    deliberately separate. ``VICTOR_STT_PRELOAD=1`` starts model warmup in a
    background thread; model downloads remain disabled unless explicitly
    enabled with ``VICTOR_STT_AUTO_DOWNLOAD=1``.

    ``process_audio`` is a synchronous VAD seam for deterministic tests and
    integrations that already own an audio stream.  Normal use calls
    ``start``; its callback only queues copied frames for worker processing.
    """

    def __init__(
        self,
        *,
        on_text: TextCallback | None = None,
        is_suppressed: SuppressionCallback | None = None,
        on_status: StatusCallback | None = None,
        on_error: ErrorCallback | None = None,
        sample_rate: int = 16000,
        frame_ms: int = 30,
        pre_roll_ms: int = 180,
        end_silence_ms: int = 420,
        hangover_ms: int = 60,
        min_speech_ms: int = 100,
        max_utterance_ms: int = 15000,
        silence_threshold: float | None = None,
        model: str | None = None,
        allow_model_download: bool | None = None,
        language: str | None = None,
        task: str | None = None,
        beam_size: int | None = None,
        no_speech_threshold: float | None = None,
        log_prob_threshold: float | None = None,
        compression_ratio_threshold: float | None = None,
        input_device: str | int | None = None,
        input_latency: str | None = None,
        audio_backend: Any | None = None,
    ) -> None:
        if sample_rate <= 0 or frame_ms <= 0:
            raise ValueError("sample_rate and frame_ms must be positive")
        if pre_roll_ms < 0 or end_silence_ms <= 0 or hangover_ms < 0:
            raise ValueError("pre_roll_ms and hangover_ms must be non-negative; end_silence_ms must be positive")
        if min_speech_ms <= 0 or max_utterance_ms <= 0:
            raise ValueError("min_speech_ms and max_utterance_ms must be positive")
        if min_speech_ms > max_utterance_ms:
            raise ValueError("min_speech_ms cannot exceed max_utterance_ms")
        self.on_text = on_text
        self.is_suppressed = is_suppressed
        self.on_status = on_status
        self.on_error = on_error
        self.sample_rate = sample_rate
        self.frame_samples = max(1, round(sample_rate * frame_ms / 1000))
        self.pre_roll_samples = max(0, round(sample_rate * pre_roll_ms / 1000))
        self.end_silence_samples = max(1, round(sample_rate * end_silence_ms / 1000))
        self.hangover_samples = max(0, round(sample_rate * hangover_ms / 1000))
        self.min_speech_samples = max(1, round(sample_rate * min_speech_ms / 1000))
        self.max_utterance_samples = max(self.frame_samples, round(sample_rate * max_utterance_ms / 1000))
        self.manual_threshold = self._configured_threshold(silence_threshold)
        # Kept as a compatibility/configuration attribute.  Adaptive mode uses
        # effective_threshold, while an explicit value remains a hard cutoff.
        self.silence_threshold = self.manual_threshold or DEFAULT_MIC_RMS_THRESHOLD
        self.model_name = (model or os.getenv("VICTOR_STT_MODEL", "base.en")).strip() or "base.en"
        self.language = (language or os.getenv("VICTOR_STT_LANGUAGE", "en")).strip() or "en"
        self.task = (task or os.getenv("VICTOR_STT_TASK", "transcribe")).strip() or "transcribe"
        configured_beam = os.getenv("VICTOR_STT_BEAM_SIZE", "1").strip()
        try:
            self.beam_size = min(10, max(1, int(beam_size if beam_size is not None else configured_beam or "1")))
        except ValueError:
            self.beam_size = 1
        if self.task not in {"transcribe", "translate"}:
            raise ValueError("VICTOR_STT_TASK must be transcribe or translate")
        if self.language.lower() == "auto":
            self.language = None
        self.no_speech_threshold = self._configured_float(
            no_speech_threshold, "VICTOR_STT_NO_SPEECH_THRESHOLD", 0.6
        )
        self.log_prob_threshold = self._configured_float(log_prob_threshold, "VICTOR_STT_LOG_PROB_THRESHOLD", -1.0)
        self.compression_ratio_threshold = self._configured_float(
            compression_ratio_threshold, "VICTOR_STT_COMPRESSION_RATIO_THRESHOLD", 2.4
        )
        configured_device = input_device if input_device is not None else os.getenv("VICTOR_INPUT_DEVICE", "").strip()
        self.input_device = self._parse_device(configured_device)
        self.input_latency = (input_latency or os.getenv("VICTOR_INPUT_LATENCY", "low")).strip() or "low"
        self.allow_model_download = (
            bool(allow_model_download)
            if allow_model_download is not None
            else os.getenv("VICTOR_STT_AUTO_DOWNLOAD", "0").strip().lower() in {"1", "true", "yes", "on"}
        )
        self._audio_backend = audio_backend
        self._stream: Any | None = None
        self._model: Any | None = None
        self._model_lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._running = False
        self._muted = False
        self._stop_event = threading.Event()
        self._audio_queue: queue.Queue[np.ndarray | object] = queue.Queue(maxsize=96)
        self._utterance_queue: queue.Queue[tuple[int, np.ndarray] | object] = queue.Queue(maxsize=8)
        self._callback_events: queue.Queue[tuple[str, Any]] = queue.Queue(maxsize=32)
        self._sentinel = object()
        self._audio_thread: threading.Thread | None = None
        self._transcribe_thread: threading.Thread | None = None
        self._pre_roll: deque[np.ndarray] = deque()
        self._pre_roll_count = 0
        self._current: list[np.ndarray] = []
        self._speech_samples = 0
        self._silence_samples = 0
        self._dip_samples = 0
        self._current_samples = 0
        self._active = False
        self._generation = 0
        self._suppression_active = False
        self._suppression_cooldown_until = 0.0
        _env_tail = os.getenv("VICTOR_ECHO_TAIL_MS")
        if _env_tail is not None:
            try:
                self.echo_tail_seconds = max(0.0, float(_env_tail) / 1000.0)
            except ValueError:
                self.echo_tail_seconds = 0.55
            self._echo_tail_explicit = True
        else:
            self.echo_tail_seconds = 0.0
            self._echo_tail_explicit = False
        self._noise_floor = NOISE_FLOOR_INITIAL
        self._overflow_events: deque[str] = deque(maxlen=8)
        self._preload_thread: threading.Thread | None = None
        self.input_level = 0.0
        self.recognition_state = "off"
        self.last_transcription_ms: float | None = None
        self._utterance_ended_at: dict[int, float] = {}
        self._calibration_remaining = 0
        self._calibration_levels: deque[float] = deque(maxlen=120)

    def calibrate_microphone(self, duration_ms: int = 600) -> bool:
        """Measure a short quiet-room sample on the worker, never record audio."""
        with self._state_lock:
            if not self._running or self._muted or self._is_currently_suppressed():
                return False
            if self.manual_threshold is not None:
                return False  # An explicit cutoff must not be overwritten.
            self._generation += 1
            self._reset_vad()
            self._drain_queue(self._audio_queue)
            self._drain_queue(self._utterance_queue)
            self._calibration_levels.clear()
            self._calibration_remaining = round(self.sample_rate * min(2000, max(200, duration_ms)) / 1000)
        self._report_status("calibrating")
        return True

    def get_diagnostics(self) -> dict[str, Any]:
        """Return numeric/status telemetry only; no captured audio or transcripts."""
        return {
            "state": self.recognition_state,
            "running": self.running,
            "input_level": self.input_level,
            "threshold": self.effective_threshold,
            "noise_floor": self.noise_floor,
            "model_loaded": self._model is not None,
            "last_transcription_ms": self.last_transcription_ms,
        }

    @property
    def running(self) -> bool:
        with self._state_lock:
            return self._running

    @property
    def muted(self) -> bool:
        with self._state_lock:
            return self._muted

    def start(self) -> None:
        """Start microphone capture; raises clearly if no local device exists."""

        with self._state_lock:
            if self._running:
                return
            if self._audio_backend is None:
                self._audio_backend = _import_optional("sounddevice")
            if self._audio_backend is None:
                error = SpeechInputUnavailable("sounddevice is not installed; microphone input is unavailable.")
                self._report_error(error)
                raise error
            self._running = True
            if not self._echo_tail_explicit and self.echo_tail_seconds == 0.0:
                self.echo_tail_seconds = 0.55
            self._stop_event.clear()
            self._generation += 1
            self._suppression_active = False
            self._drain_queue(self._audio_queue)
            self._drain_queue(self._utterance_queue)
            self._reset_vad(reset_noise=True)
            self._audio_thread = threading.Thread(target=self._audio_loop, name="victor-audio-vad", daemon=True)
            self._transcribe_thread = threading.Thread(
                target=self._transcription_loop, name="victor-audio-stt", daemon=True
            )
            self._audio_thread.start()
            self._transcribe_thread.start()
        try:
            stream_options = {
                "samplerate": self.sample_rate,
                "channels": 1,
                "dtype": "int16",
                "blocksize": self.frame_samples,
                "latency": self.input_latency,
                "callback": self._audio_callback,
            }
            if self.input_device is not None:
                stream_options["device"] = self.input_device
            self._stream = self._audio_backend.InputStream(**stream_options)
            self._stream.start()
            self._report_status("listening")
            if self._env_flag("VICTOR_STT_PRELOAD", False):
                self.preload_model(background=True)
        except Exception as exc:
            self.stop()
            error = SpeechInputUnavailable(f"microphone could not be opened: {exc}")
            self._report_error(error)
            raise error from exc

    def stop(self) -> None:
        """Stop capture and worker threads without loading a recognizer."""

        with self._state_lock:
            was_running = self._running
            self._running = False
            self._stop_event.set()
            self._generation += 1
            self._calibration_remaining = 0
            self.input_level = 0.0
            stream = self._stream
            self._stream = None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as exc:
                self._report_error(exc)
        for pending in (self._audio_thread, self._transcribe_thread):
            if pending is not None and threading.current_thread() is not pending:
                pending.join(timeout=1.5)
        self._audio_thread = None
        self._transcribe_thread = None
        self._drain_queue(self._audio_queue)
        self._drain_queue(self._utterance_queue)
        self._drain_queue(self._callback_events)
        self._reset_vad()
        if was_running:
            self._report_status("stopped")

    close = stop

    def preload_model(self, *, background: bool = True) -> Any:
        """Load the local recognizer without making ``start`` wait for it.

        ``background=True`` is suitable for UI startup and reports failures via
        the normal status/error callbacks.  ``background=False`` is an explicit
        synchronous warmup for callers that want to pay setup cost up front.
        Model download remains opt-in through ``allow_model_download`` or
        ``VICTOR_STT_AUTO_DOWNLOAD=1``.
        """

        if not background:
            return self._ensure_model()
        with self._state_lock:
            if self._preload_thread is not None and self._preload_thread.is_alive():
                return self._preload_thread

            def load() -> None:
                try:
                    self._ensure_model()
                except Exception as exc:
                    self._report_error(exc)
                    self._report_status("error")

            self._preload_thread = threading.Thread(target=load, name="victor-stt-preload", daemon=True)
            self._preload_thread.start()
            return self._preload_thread

    warmup = preload_model

    def set_muted(self, muted: bool) -> None:
        """Mute/unmute capture. Muting immediately resets an in-progress turn."""

        with self._state_lock:
            self._muted = bool(muted)
            self._generation += 1
            self._calibration_remaining = 0
            self.input_level = 0.0
        if muted:
            self._reset_vad()
            # Do not let frames captured before mute become a turn after the
            # user unmutes. The callback remains nonblocking while this drain
            # only removes already-buffered frames.
            while True:
                try:
                    self._audio_queue.get_nowait()
                except queue.Empty:
                    break
                else:
                    self._audio_queue.task_done()
            self._drain_queue(self._utterance_queue)
        self._report_status("muted" if muted else "listening")

    def process_audio(self, frame: Any) -> bool:
        """Run VAD for one frame; returns whether an utterance ended.

        This helper does not invoke the recognizer.  It is useful for tests and
        for an application that supplies frames from another local capture
        implementation.
        """

        return self._consume_frame(self._to_int16_frame(frame))

    def pending_utterances(self) -> int:
        """Return the number of complete utterances awaiting transcription."""

        return self._utterance_queue.qsize()

    def _audio_callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        if not self._running or self._muted or self._stop_event.is_set():
            return
        if status:
            self._queue_callback_event("status", "audio_warning")
        try:
            frame = self._to_int16_frame(indata)
            self._audio_queue.put_nowait(frame.copy())
        except queue.Full:
            # Dropping an input frame is preferable to blocking PortAudio's
            # real-time callback and stalling the host application.
            self._note_overflow("audio_overflow")
        except Exception as exc:
            # The PortAudio callback must only copy/enqueue; callbacks into UI
            # or application code happen on the worker below.
            try:
                self._callback_events.put_nowait(("error", exc))
            except queue.Full:
                self._note_overflow("callback_event_overflow")

    def _audio_loop(self) -> None:
        while not self._stop_event.is_set() or not self._audio_queue.empty():
            try:
                frame = self._audio_queue.get(timeout=0.05)
            except queue.Empty:
                continue
            try:
                if frame is self._sentinel:
                    return
                self._consume_frame(frame)  # type: ignore[arg-type]
            except Exception as exc:
                self._queue_callback_event("error", exc)
                self._queue_callback_event("status", "error")
            finally:
                self._audio_queue.task_done()
            self._drain_callback_events()

    def _transcription_loop(self) -> None:
        while not self._stop_event.is_set():
            self._drain_callback_events()
            try:
                audio = self._utterance_queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if audio is self._sentinel:
                self._utterance_queue.task_done()
                return
            try:
                generation, samples = audio  # type: ignore[misc]
                if not self._can_deliver(generation):
                    continue
                started = time.monotonic()
                self._report_status("transcribing")
                text = self._transcribe(samples)
                if text and self._can_deliver(generation) and self.on_text is not None:
                    self.last_transcription_ms = round((time.monotonic() - started) * 1000, 1)
                    self.on_text(text)
                elif self._can_deliver(generation):
                    self._report_status("listening")
            except Exception as exc:
                self._report_error(exc)
                self._report_status("error")
            finally:
                self._utterance_queue.task_done()

    def _consume_frame(self, frame: np.ndarray) -> bool:
        frame = self._to_int16_frame(frame)
        if frame.size == 0:
            return False
        with self._state_lock:
            muted = self._muted
        if muted or self._is_currently_suppressed():
            self._reset_vad()
            self.input_level = 0.0
            self._calibration_remaining = 0
            return False
        with self._state_lock:
            self._suppression_active = False
        rms = self._rms(frame)
        self.input_level = min(1.0, rms / 0.08)
        if self._calibration_remaining:
            self._calibration_levels.append(rms)
            self._calibration_remaining = max(0, self._calibration_remaining - frame.size)
            if not self._calibration_remaining:
                measured = float(np.quantile(tuple(self._calibration_levels), 0.35))
                self._noise_floor = min(MAX_NOISE_FLOOR, max(MIN_NOISE_FLOOR, measured))
                self._calibration_levels.clear()
                self._report_status("listening")
            return False
        # Hysteresis keeps quiet consonants and brief dips inside an utterance.
        voiced = rms >= self.effective_threshold * (0.7 if self._active else 1.0)
        if not voiced and not self._active:
            self._adapt_noise_floor(rms)
        if not self._active:
            if voiced:
                prefix = list(self._pre_roll)
                self._current = prefix + [frame]
                self._current_samples = sum(part.size for part in self._current)
                self._speech_samples = int(frame.size)
                self._silence_samples = 0
                self._dip_samples = 0
                self._active = True
                self._clear_pre_roll()
                self._queue_callback_event("status", "listening")
            else:
                self._append_pre_roll(frame)
            return False

        self._current.append(frame)
        self._current_samples += int(frame.size)
        if voiced:
            self._speech_samples += int(frame.size)
            self._silence_samples = 0
            self._dip_samples = 0
        else:
            self._dip_samples += int(frame.size)
            self._silence_samples += int(frame.size)
        utterance_ended = (
            self._silence_samples >= self.end_silence_samples and self._dip_samples >= self.hangover_samples
            or self._current_samples >= self.max_utterance_samples
        )
        if not utterance_ended:
            return False
        current = np.concatenate(self._current).astype(np.int16, copy=False)
        accepted = False
        if self._speech_samples >= self.min_speech_samples:
            try:
                with self._state_lock:
                    generation = self._generation
                self._utterance_queue.put_nowait((generation, current.copy()))
                accepted = True
                self._queue_callback_event("status", "transcribing")
            except queue.Full:
                self._note_overflow("transcription_overflow")
        self._reset_vad()
        if not accepted:
            self._queue_callback_event("status", "listening")
        return accepted

    def _transcribe(self, audio: np.ndarray) -> str:
        model = self._ensure_model()
        samples = audio.astype(np.float32) / 32768.0
        segments, _info = model.transcribe(
            samples,
            language=self.language,
            task=self.task,
            beam_size=self.beam_size,
            condition_on_previous_text=False,
            vad_filter=False,
            no_speech_threshold=self.no_speech_threshold,
            log_prob_threshold=self.log_prob_threshold,
            compression_ratio_threshold=self.compression_ratio_threshold,
        )
        accepted: list[str] = []
        for segment in segments:
            text = str(getattr(segment, "text", segment)).strip()
            if not text or not any(character.isalnum() for character in text):
                continue
            no_speech_prob = getattr(segment, "no_speech_prob", None)
            avg_logprob = getattr(segment, "avg_logprob", None)
            compression_ratio = getattr(segment, "compression_ratio", None)
            if no_speech_prob is not None and float(no_speech_prob) >= self.no_speech_threshold:
                continue
            if avg_logprob is not None and float(avg_logprob) < self.log_prob_threshold:
                continue
            if compression_ratio is not None and float(compression_ratio) > self.compression_ratio_threshold:
                continue
            if _is_phantom_stt(text) or len(text.strip()) <= 1:
                continue
            accepted.append(text)
        return " ".join(accepted).strip()

    def _ensure_model(self) -> Any:
        with self._model_lock:
            if self._model is not None:
                return self._model
            faster_whisper = _import_optional("faster_whisper")
            if faster_whisper is None:
                raise SpeechInputUnavailable(
                    "faster-whisper is not installed; install requirements-voice.txt for local STT."
                )
            self._report_status("loading_model")
            device = os.getenv("VICTOR_WHISPER_DEVICE", "cpu").strip() or "cpu"
            compute_type = os.getenv("VICTOR_WHISPER_COMPUTE", "int8").strip() or "int8"
            try:
                self._model = faster_whisper.WhisperModel(
                    self.model_name,
                    device=device,
                    compute_type=compute_type,
                    local_files_only=not self.allow_model_download,
                )
            except Exception as exc:
                if device != "cpu" or compute_type != "int8":
                    try:
                        self._model = faster_whisper.WhisperModel(
                            self.model_name,
                            device="cpu",
                            compute_type="int8",
                            local_files_only=not self.allow_model_download,
                        )
                        return self._model
                    except Exception:
                        pass
                if self.allow_model_download:
                    raise SpeechInputUnavailable(f"STT model '{self.model_name}' could not be loaded: {exc}") from exc
                raise SpeechInputUnavailable(
                    f"STT model '{self.model_name}' is not available in the local cache. "
                    "Set VICTOR_STT_AUTO_DOWNLOAD=1 (or allow_model_download=True) to permit its download."
                ) from exc
            return self._model

    @property
    def effective_threshold(self) -> float:
        """Current RMS cutoff; an explicit/env threshold is a hard override."""

        if self.manual_threshold is not None:
            return self.manual_threshold
        return min(
            MAX_ADAPTIVE_THRESHOLD,
            max(
                MIN_ADAPTIVE_THRESHOLD,
                self._noise_floor * NOISE_THRESHOLD_MULTIPLIER + NOISE_THRESHOLD_MARGIN,
            ),
        )

    @property
    def noise_floor(self) -> float:
        """Current slowly adapting non-speech RMS estimate."""

        return self._noise_floor

    def _adapt_noise_floor(self, rms: float) -> None:
        if self.manual_threshold is not None:
            return
        if rms < self.effective_threshold:
            updated = self._noise_floor + (rms - self._noise_floor) * NOISE_FLOOR_ADAPT_RATE
            self._noise_floor = min(MAX_NOISE_FLOOR, max(MIN_NOISE_FLOOR, updated))

    def _is_currently_suppressed(self) -> bool:
        now = time.monotonic()
        if self.is_suppressed is None:
            return now < self._suppression_cooldown_until
        try:
            suppressed = bool(self.is_suppressed())
            with self._state_lock:
                if suppressed:
                    self._suppression_cooldown_until = now + self.echo_tail_seconds
                    if not self._suppression_active:
                        self._generation += 1
                    self._suppression_active = True
                    return True
                if now < self._suppression_cooldown_until:
                    self._suppression_active = True
                    return True
                self._suppression_active = False
            return False
        except Exception as exc:
            self._queue_callback_event("error", exc)
            return True

    @staticmethod
    def _to_int16_frame(frame: Any) -> np.ndarray:
        array = np.asarray(frame)
        if array.ndim > 1:
            array = array[:, 0]
        if np.issubdtype(array.dtype, np.floating):
            values = np.clip(array.astype(np.float32), -1.0, 1.0) * 32767.0
            return values.astype(np.int16, copy=False).reshape(-1)
        return array.astype(np.int16, copy=False).reshape(-1)

    def _rms(self, frame: np.ndarray) -> float:
        values = frame.astype(np.float32) / 32768.0
        return float(np.sqrt(np.mean(values * values))) if values.size else 0.0

    def _append_pre_roll(self, frame: np.ndarray) -> None:
        if self.pre_roll_samples <= 0:
            return
        self._pre_roll.append(frame.copy())
        self._pre_roll_count += int(frame.size)
        while self._pre_roll and self._pre_roll_count > self.pre_roll_samples:
            removed = self._pre_roll.popleft()
            self._pre_roll_count -= int(removed.size)

    def _clear_pre_roll(self) -> None:
        self._pre_roll.clear()
        self._pre_roll_count = 0

    def _reset_vad(self, *, reset_noise: bool = False) -> None:
        self._active = False
        self._current = []
        self._speech_samples = 0
        self._silence_samples = 0
        self._dip_samples = 0
        self._current_samples = 0
        self._clear_pre_roll()
        if reset_noise:
            self._reset_noise_floor()

    def _reset_noise_floor(self) -> None:
        self._noise_floor = NOISE_FLOOR_INITIAL

    def _can_deliver(self, generation: int) -> bool:
        with self._state_lock:
            if not self._running or self._muted or generation != self._generation or self._suppression_active:
                return False
        if self._is_currently_suppressed():
            return False
        with self._state_lock:
            return (
                self._running
                and not self._muted
                and generation == self._generation
                and not self._suppression_active
            )

    def _queue_callback_event(self, kind: str, value: Any) -> None:
        try:
            self._callback_events.put_nowait((kind, value))
        except queue.Full:
            self._note_overflow("callback_event_overflow")

    def _note_overflow(self, kind: str) -> None:
        # This is intentionally a lock-free marker: it may be set by the
        # PortAudio callback, where waiting for a state lock is unsafe.
        self._overflow_events.append(kind)

    def _drain_callback_events(self) -> None:
        while True:
            try:
                kind, value = self._callback_events.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                self._report_status(str(value))
            elif kind == "error" and isinstance(value, Exception):
                self._report_error(value)
            self._callback_events.task_done()
        while self._overflow_events:
            self._report_status(self._overflow_events.popleft())

    @staticmethod
    def _drain_queue(target: queue.Queue[Any]) -> None:
        while True:
            try:
                target.get_nowait()
            except queue.Empty:
                return
            else:
                target.task_done()

    @staticmethod
    def _env_flag(name: str, default: bool) -> bool:
        value = os.getenv(name)
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "on"}

    @classmethod
    def _configured_threshold(cls, value: float | None) -> float | None:
        configured = os.getenv("VICTOR_STT_RMS_THRESHOLD")
        legacy = os.getenv("VICTOR_MIC_RMS_THRESHOLD")
        # Older configs used the Gemini raw-int16 threshold name. Accept it
        # only when the value is already normalized; raw values such as 70
        # must not accidentally become a local 1.0 cutoff.
        if not configured and legacy:
            try:
                if 0 < float(legacy) <= 1:
                    configured = legacy
            except ValueError:
                configured = None
        selected = value if value is not None else (configured if configured and configured.strip() else None)
        if selected is None:
            return None
        try:
            threshold = float(selected)
        except (TypeError, ValueError) as exc:
            raise ValueError("VICTOR_STT_RMS_THRESHOLD must be normalized RMS between 0 and 1") from exc
        if not math.isfinite(threshold) or not 0 < threshold <= 1:
            raise ValueError("VICTOR_STT_RMS_THRESHOLD must be normalized RMS between 0 and 1")
        return threshold

    @staticmethod
    def _configured_float(value: float | None, env_name: str, default: float) -> float:
        selected = value if value is not None else os.getenv(env_name, str(default))
        try:
            result = float(selected)
            if not math.isfinite(result):
                raise ValueError("not finite")
            return result
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{env_name} must be numeric") from exc

    @staticmethod
    def _parse_device(value: str | int | None) -> str | int | None:
        if value is None or value == "":
            return None
        if isinstance(value, int):
            return value
        text = str(value).strip()
        try:
            return int(text)
        except ValueError:
            return text

    def _report_status(self, status: str) -> None:
        self.recognition_state = status
        if self.on_status is not None:
            try:
                self.on_status(status)
            except Exception:
                pass

    def _report_error(self, error: Exception) -> None:
        if self.on_error is not None:
            try:
                self.on_error(error)
            except Exception:
                pass


__all__ = ["LocalSpeechInput", "SpeechInputError", "SpeechInputUnavailable"]
