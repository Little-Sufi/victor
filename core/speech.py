"""Provider-independent speech output for VICTOR.

The module deliberately does not import an audio or cloud provider at import
time.  ``FixedVoiceOutput`` owns a small worker queue and selects a backend
only when the first utterance is actually spoken.  Named profiles describe
voice direction and pacing; they are style presets and do not claim to clone
an actor or character recording.

The default selection order is:

* Piper, when ``PIPER_MODEL`` points at a local ONNX model and Piper is
  installed;
* ElevenLabs, only when an API key *and* a profile/default voice id are
  explicitly configured;
* Windows SAPI, which is local and free when pywin32 is available.

No paid network service is selected merely because it is installed or because
an API key happens to be present without a voice id. Piper applies a modest
profile-specific low-frequency tilt and gain to its PCM stream for a deeper,
more synthetic direction while keeping the configured model's intelligibility.
"""

from __future__ import annotations

import importlib
import html
import os
import queue
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

import numpy as np

from .voice_profiles import resolve_voice_profile


class SpeechError(RuntimeError):
    """Base exception for speech output failures."""


class SpeechBackendUnavailable(SpeechError):
    """Raised when no configured local or explicitly configured cloud backend exists."""


class SpeechBackend(Protocol):
    """The intentionally small backend contract used by ``FixedVoiceOutput``."""

    def speak(self, text: str, profile: str, cancel_event: threading.Event) -> None:
        """Render one sentence, returning when it has been played or cancelled."""

    def stop(self) -> None:
        """Stop any currently playing audio."""


StatusCallback = Callable[[str], None]
ErrorCallback = Callable[[Exception], None]


def _profile_key(profile: str) -> str:
    key, _ = resolve_voice_profile(profile or "optimus_prime")
    return key


def chunk_sentences(text: str) -> list[str]:
    """Split text into readable, non-empty sentence chunks.

    Punctuation stays attached to the sentence.  Newlines also form boundaries
    so streamed provider replies do not wait for an entire paragraph.  This is
    intentionally a conservative splitter: it does not attempt linguistic
    abbreviation detection and never changes the spoken text.
    """

    normalized = re.sub(r"[ \t\f\v]+", " ", str(text or "")).strip()
    if not normalized:
        return []
    # Keep closing quotes/brackets with terminal punctuation. Requiring
    # whitespace after punctuation avoids splitting decimal numbers such as
    # 3.14.
    pattern = r"\r?\n+|(?<=[.!?。！？])(?:[\"'’”»\)\]]*)[ ]+"
    pieces = re.split(pattern, normalized)
    return [piece.strip() for piece in pieces if piece.strip()]


@dataclass(frozen=True)
class _SpeechItem:
    text: str
    profile: str
    generation: int
    stream_id: int | None = None


class FixedVoiceOutput:
    """A nonblocking, bounded text-to-speech output queue.

    ``speak`` only chunks and enqueues text; all provider initialization and
    playback happen on a daemon worker.  ``backend`` and ``backend_factory``
    are useful for deterministic host tests and let an integrator supply a
    local backend without changing this API.

    Status callback values are ``queued``, ``speaking``, ``idle``,
    ``interrupted``, ``stopped``, and ``error``.  The error callback receives
    the original exception object.
    """

    def __init__(
        self,
        *,
        max_queue_size: int = 32,
        on_status: StatusCallback | None = None,
        on_error: ErrorCallback | None = None,
        backend: SpeechBackend | None = None,
        backend_factory: Callable[[], SpeechBackend] | None = None,
    ) -> None:
        if max_queue_size < 1:
            raise ValueError("max_queue_size must be at least 1")
        if backend is not None and backend_factory is not None:
            raise ValueError("pass either backend or backend_factory, not both")
        self.max_queue_size = max_queue_size
        self.on_status = on_status
        self.on_error = on_error
        self._queue: queue.Queue[_SpeechItem | object] = queue.Queue(maxsize=max_queue_size)
        self._stop_sentinel = object()
        self._state_lock = threading.RLock()
        self._current_cancel: threading.Event | None = None
        self._backend: SpeechBackend | None = backend
        self._backend_factory = backend_factory
        self._backend_init_attempted = backend is not None
        self._generation = 0
        self._stream_counter = 0
        self._stream_depth = 0
        try:
            self._acoustic_tail = max(0.0, float(os.getenv("VICTOR_SPEECH_TAIL_SECONDS", "0.18")))
        except ValueError:
            self._acoustic_tail = 0.18
        self._speaking = False
        self._stopped = False
        self._muted = False
        self._worker = threading.Thread(target=self._run, name="victor-speech", daemon=True)
        self._worker.start()

    @property
    def speaking(self) -> bool:
        """Whether a backend is currently rendering an utterance."""

        with self._state_lock:
            return self._speaking

    @property
    def is_speaking(self) -> bool:
        """Compatibility alias for callers that use an ``is_*`` flag."""

        return self.speaking

    @property
    def muted(self) -> bool:
        """Whether vocal speech output is currently muted."""
        with self._state_lock:
            return self._muted

    @property
    def is_muted(self) -> bool:
        """Compatibility alias for muted."""
        return self.muted

    def set_muted(self, muted: bool = True) -> None:
        """Mute or unmute voice audio output."""
        with self._state_lock:
            self._muted = bool(muted)
        if self._muted:
            self.interrupt()

    @property
    def output_level(self) -> float:
        """Activity level for HUDs when a text backend has no PCM analyser."""

        return 0.72 if self.speaking else 0.0

    def begin_stream(self, profile: str = "optimus_prime") -> int:
        """Keep the speaking/echo gate open while streamed chunks are produced."""
        with self._state_lock:
            if self._stopped:
                return 0
            self._stream_counter += 1
            sid = self._stream_counter
            if not hasattr(self, "_active_streams"):
                self._active_streams: set[int] = set()
            self._active_streams.add(sid)
            self._stream_depth = len(self._active_streams)
            return sid

    def end_stream(self, stream_id: int | None = None) -> None:
        """Close a streamed utterance after its final queued chunk."""
        with self._state_lock:
            active_streams = getattr(self, "_active_streams", None)
            if active_streams is not None and stream_id is not None:
                active_streams.discard(stream_id)
                self._stream_depth = len(active_streams)
            elif self._stream_depth:
                self._stream_depth -= 1
            should_idle = self._stream_depth == 0 and self._queue.empty() and self._current_cancel is None
        if should_idle:
            self._set_speaking(False)

    def speak(
        self,
        text: str,
        profile: str = "optimus_prime",
        *,
        wait: bool = False,
        stream_id: int | None = None,
    ) -> bool:
        """Queue text without blocking the caller.

        Returns ``True`` when all sentence chunks were accepted.  A full queue
        rejects the whole call and returns ``False`` rather than dropping a
        partial reply or blocking a provider/UI thread.
        """

        chunks = chunk_sentences(text)
        if not chunks:
            return False
        # A complete long reply is one bounded queue item.  Streamed replies
        # still enqueue individual sentences, but this prevents a normal
        # ``speak(long_reply)`` call from silently dropping sentences merely
        # because it has more than the queue capacity.
        if len(chunks) > self.max_queue_size and not wait:
            chunks = [str(text).strip()]
        profile_key = _profile_key(profile)
        with self._state_lock:
            if self._stopped or self._muted:
                return False
            # qsize is advisory, but the subsequent put_nowait still makes the
            # bounded guarantee authoritative in the presence of the worker.
            # Streamed replies use bounded backpressure instead of rejecting a
            # sentence when the local voice briefly falls behind.
            if not wait and self._queue.qsize() + len(chunks) > self.max_queue_size:
                return False
            generation = self._generation
            inserted = 0
            try:
                for chunk in chunks:
                    item = _SpeechItem(chunk, profile_key, generation, stream_id)
                    if wait:
                        while True:
                            try:
                                self._queue.put(item, timeout=0.05)
                                break
                            except queue.Full:
                                if self._stopped or generation != self._generation:
                                    raise queue.Full
                    else:
                        self._queue.put_nowait(item)
                    inserted += 1
            except queue.Full:
                # This path is rare (the worker can race qsize); clear only the
                # items inserted by this call so no partial reply is retained.
                retained: list[_SpeechItem | object] = []
                while True:
                    try:
                        item = self._queue.get_nowait()
                    except queue.Empty:
                        break
                    if isinstance(item, _SpeechItem) and item.generation == generation and item.stream_id == stream_id and item.text in chunks:
                        continue
                    retained.append(item)
                for item in retained:
                    try:
                        self._queue.put_nowait(item)
                    except queue.Full:
                        break
                return False
        self._notify_status("queued")
        return True

    def interrupt(self) -> None:
        """Cancel current playback and discard all queued sentences."""

        with self._state_lock:
            self._generation += 1
            self._stream_depth = 0
            current_cancel = self._current_cancel
            if current_cancel is not None:
                current_cancel.set()
            while True:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    break
            backend = self._backend
        if backend is not None:
            # Provider objects with thread-affine resources (notably SAPI COM)
            # only receive a cancellation request here. Their owning worker
            # performs the actual purge/close after speak() returns.
            request_stop = getattr(backend, "request_stop", None)
            if callable(request_stop):
                try:
                    request_stop()
                except Exception:
                    pass
            else:
                self._safe_backend_stop(backend)
        self._set_speaking(False)
        self._notify_status("interrupted")

    def stop(self) -> None:
        """Stop playback, discard queued text, and close the worker."""

        with self._state_lock:
            if self._stopped:
                return
            self._stopped = True
        self.interrupt()
        # interrupt() made space in the bounded queue.
        self._queue.put_nowait(self._stop_sentinel)
        if threading.current_thread() is not self._worker:
            self._worker.join(timeout=2.0)
        self._notify_status("stopped")

    close = stop

    def _run(self) -> None:
        while True:
            item = self._queue.get()
            if item is self._stop_sentinel:
                self._close_backend()
                return
            if not isinstance(item, _SpeechItem):
                continue
            with self._state_lock:
                if self._stopped or self._muted or item.generation != self._generation:
                    continue
                cancel_event = threading.Event()
                self._current_cancel = cancel_event
            backend: SpeechBackend | None = None
            spoke_any = False
            try:
                backend = self._ensure_backend()
                with self._state_lock:
                    valid = not self._stopped and item.generation == self._generation
                if not valid:
                    continue
                self._set_speaking(True)
                spoke_any = True
                backend.speak(item.text, item.profile, cancel_event)
            except Exception as exc:  # a backend must not kill the queue thread
                self._notify_error(exc)
                self._notify_status("error")
            finally:
                if backend is not None and cancel_event.is_set():
                    # This is deliberately on the speech worker. It lets
                    # stream backends close safely and lets SAPI purge on its
                    # COM-owning thread.
                    self._safe_backend_stop(backend)
                with self._state_lock:
                    self._current_cancel = None
                    keep_open = (self._stream_depth > 0 or not self._queue.empty()) and not self._stopped
                if spoke_any and not keep_open:
                    # Keep the local mic gate closed for the short acoustic
                    # tail after the last buffer reaches the backend.
                    deadline = time.monotonic() + self._acoustic_tail
                    while time.monotonic() < deadline:
                        with self._state_lock:
                            if self._stopped or self._stream_depth > 0 or not self._queue.empty():
                                keep_open = True
                                break
                        time.sleep(min(0.01, max(0.0, deadline - time.monotonic())))
                    if not keep_open:
                        self._set_speaking(False)
                elif not spoke_any and not keep_open and self.speaking:
                    self._set_speaking(False)

    def _close_backend(self) -> None:
        backend = self._backend
        if backend is None:
            return
        close = getattr(backend, "close", None)
        try:
            (close if callable(close) else backend.stop)()
        except Exception as exc:
            self._notify_error(exc)

    def _ensure_backend(self) -> SpeechBackend:
        with self._state_lock:
            if self._backend is not None:
                return self._backend
            if self._backend_init_attempted:
                raise SpeechBackendUnavailable("Speech backend initialization failed.")
            self._backend_init_attempted = True
        try:
            backend = self._backend_factory() if self._backend_factory else _select_backend()
        except Exception as exc:
            raise SpeechBackendUnavailable(str(exc)) from exc
        with self._state_lock:
            self._backend = backend
        return backend

    def _set_speaking(self, value: bool) -> None:
        with self._state_lock:
            changed = self._speaking != value
            self._speaking = value
        if changed:
            self._notify_status("speaking" if value else "idle")

    def _notify_status(self, status: str) -> None:
        if self.on_status is not None:
            try:
                self.on_status(status)
            except Exception:
                pass

    def _notify_error(self, error: Exception) -> None:
        if self.on_error is not None:
            try:
                self.on_error(error)
            except Exception:
                pass

    @staticmethod
    def _safe_backend_stop(backend: SpeechBackend) -> None:
        try:
            backend.stop()
        except Exception:
            pass


def _optional_import(*names: str) -> Any | None:
    for name in names:
        try:
            return importlib.import_module(name)
        except ImportError:
            continue
    return None


def _configured_output_device() -> str | int | None:
    value = os.getenv("VICTOR_OUTPUT_DEVICE", "").strip()
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return value


def _configured_elevenlabs_voice(profile: str) -> str:
    key = _profile_key(profile).upper()
    profile_voice = os.getenv(f"ELEVENLABS_VOICE_ID_{key}", "").strip()
    if key == "OPTIMUS_PRIME":
        profile_voice = profile_voice or os.getenv("ELEVENLABS_VOICE_ID_OPTIMUS", "").strip()
    return (
        profile_voice
        or os.getenv("ELEVENLABS_DEFAULT_VOICE_ID", "").strip()
        or os.getenv("ELEVENLABS_VOICE_ID", "").strip()
    )


def _any_configured_elevenlabs_voice() -> str:
    """Return one explicit voice id so profile-specific ids can activate auto mode."""

    for profile in ("optimus_prime", "megatron", "ultron", "Victor"):
        voice = _configured_elevenlabs_voice(profile)
        if voice:
            return voice
    return ""


def _select_backend() -> SpeechBackend:
    """Select a backend without opening a device or making a network call."""

    requested = os.getenv("VICTOR_SPEECH_BACKEND", "auto").strip().lower()
    if requested not in {"auto", "kokoro", "piper", "elevenlabs", "sapi"}:
        raise SpeechBackendUnavailable("VICTOR_SPEECH_BACKEND must be auto, kokoro, piper, elevenlabs, or sapi.")
    reasons: list[str] = []

    kokoro_model = os.getenv("KOKORO_MODEL", "").strip()
    kokoro_voices = os.getenv("KOKORO_VOICES", "").strip()
    if requested in {"auto", "kokoro"} and kokoro_model:
        if not Path(kokoro_model).is_file():
            reasons.append(f"KOKORO_MODEL does not point to a file: {kokoro_model}")
        elif _optional_import("kokoro_onnx") is not None:
            try:
                return _KokoroBackend(kokoro_model, kokoro_voices or str(Path(kokoro_model).with_name("voices-v1.0.bin")))
            except Exception as exc:
                reasons.append(f"Kokoro unavailable: {exc}")
        else:
            reasons.append("kokoro-onnx is not installed.")
    elif requested == "kokoro":
        reasons.append("KOKORO_MODEL is not configured.")

    model_path = os.getenv("PIPER_MODEL", "").strip()
    if requested in {"auto", "piper"} and model_path:
        if not Path(model_path).is_file():
            reasons.append(f"PIPER_MODEL does not point to a file: {model_path}")
        elif _optional_import("piper", "piper.voice") is not None:
            try:
                return _PiperBackend(model_path)
            except Exception as exc:
                reasons.append(f"Piper unavailable: {exc}")
        else:
            reasons.append("Piper is not installed (install the optional piper-tts extra).")
    elif requested == "piper":
        reasons.append("PIPER_MODEL is not configured.")

    if requested in {"auto", "elevenlabs"}:
        key = os.getenv("ELEVENLABS_API_KEY", "").strip()
        voice = _any_configured_elevenlabs_voice()
        if key and voice:
            try:
                return _ElevenLabsBackend(key, voice)
            except Exception as exc:
                reasons.append(f"ElevenLabs unavailable: {exc}")
        elif requested == "elevenlabs":
            reasons.append("ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID (or default) are both required.")
        elif key:
            reasons.append("ELEVENLABS_API_KEY is set but no explicit voice id is configured; paid audio is disabled.")

    if requested in {"auto", "sapi"}:
        if os.name == "nt":
            win32com = _optional_import("win32com.client")
            if win32com is not None:
                try:
                    return _SapiBackend(win32com)
                except Exception as exc:
                    reasons.append(f"Windows SAPI unavailable: {exc}")
            else:
                reasons.append("pywin32 is not installed for Windows SAPI.")
        else:
            reasons.append("Windows SAPI is available only on Windows.")

    if requested in {"auto", "system", "say", "espeak"}:
        import shutil
        import sys
        if sys.platform == "darwin" and shutil.which("say"):
            return _SubprocessTTSBackend("say")
        if sys.platform.startswith("linux"):
            for cmd in ("spd-say", "espeak-ng", "espeak"):
                if shutil.which(cmd):
                    return _SubprocessTTSBackend(cmd)
        reasons.append("No system CLI TTS binary (say, spd-say, espeak-ng) found.")

    detail = "; ".join(reasons) or "no backend was configured"
    raise SpeechBackendUnavailable(f"No speech backend is available: {detail}")


class _SubprocessTTSBackend:
    """Interruptible local system TTS fallback for macOS (say) and Linux (spd-say/espeak-ng)."""

    def __init__(self, binary: str) -> None:
        self._binary = binary
        self._lock = threading.Lock()
        self._proc: Any | None = None
        self._cancel_requested = threading.Event()

    def _build_argv(self, text: str, profile: str) -> list[str]:
        rate_mod = 0
        key = _profile_key(profile)
        if key in {"optimus_prime", "megatron"}:
            rate_mod = -10
        if self._binary == "say":
            wpm = max(130, 185 + rate_mod)
            return ["say", "-r", str(wpm), "--", text]
        if self._binary == "spd-say":
            return ["spd-say", "--wait", "-r", str(rate_mod), "--", text]
        # espeak-ng / espeak
        wpm = max(120, 165 + rate_mod)
        return [self._binary, "-s", str(wpm), "--", text]

    def speak(self, text: str, profile: str, cancel_event: threading.Event) -> None:
        import subprocess
        self._cancel_requested.clear()
        if cancel_event.is_set() or not text.strip():
            return
        argv = self._build_argv(text, profile)
        with self._lock:
            self._proc = subprocess.Popen(
                argv,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc = self._proc
        try:
            while proc.poll() is None:
                if cancel_event.is_set() or self._cancel_requested.is_set():
                    try:
                        proc.terminate()
                        proc.wait(timeout=1.0)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    return
                time.sleep(0.02)
        finally:
            with self._lock:
                if self._proc is proc:
                    self._proc = None

    def request_stop(self) -> None:
        self._cancel_requested.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    def stop(self) -> None:
        self.request_stop()

    close = stop


class _KokoroBackend:
    """Offline neural TTS backend powered by Kokoro-82M (kokoro-onnx)."""

    _VOICES = {
        "optimus_prime": "am_adam",
        "megatron": "am_michael",
        "ultron": "bm_george",
        "Victor": "am_adam",
    }

    def __init__(self, model_path: str, voices_path: str) -> None:
        kokoro_mod = _optional_import("kokoro_onnx")
        if kokoro_mod is None or not hasattr(kokoro_mod, "Kokoro"):
            raise SpeechBackendUnavailable("kokoro-onnx package is required for Kokoro TTS")
        self._kokoro = kokoro_mod.Kokoro(model_path, voices_path)
        self._stream: Any | None = None
        self._stream_rate: int | None = None
        self._lock = threading.Lock()
        self._cancel_requested = threading.Event()

    def speak(self, text: str, profile: str, cancel_event: threading.Event) -> None:
        sounddevice = _optional_import("sounddevice")
        if sounddevice is None:
            raise SpeechBackendUnavailable("sounddevice is required for Kokoro playback")
        self._cancel_requested.clear()
        voice = os.getenv("VICTOR_KOKORO_VOICE") or self._VOICES.get(_profile_key(profile), "am_adam")
        try:
            speed = max(0.6, min(1.8, float(os.getenv("VICTOR_KOKORO_SPEED", "1.0"))))
        except ValueError:
            speed = 1.0
        for sentence in (chunk_sentences(text) or [text]):
            if cancel_event.is_set() or self._cancel_requested.is_set():
                return
            samples, sample_rate = self._kokoro.create(sentence, voice=voice, speed=speed, lang="en-us")
            pcm = np.clip(np.asarray(samples, dtype=np.float32) * 32767.0, -32768, 32767).astype(np.int16).tobytes()
            bytes_per_chunk = max(2, int(sample_rate * 0.020) * 2)
            for offset in range(0, len(pcm), bytes_per_chunk):
                if cancel_event.is_set() or self._cancel_requested.is_set():
                    return
                part = pcm[offset:offset + bytes_per_chunk]
                with self._lock:
                    if self._stream is None or self._stream_rate != sample_rate:
                        self._close_stream_locked()
                        options = {"samplerate": sample_rate, "channels": 1, "dtype": "int16", "blocksize": 0}
                        device = _configured_output_device()
                        if device is not None:
                            options["device"] = device
                        self._stream = sounddevice.RawOutputStream(**options)
                        self._stream.start()
                        self._stream_rate = sample_rate
                    if self._stream is not None:
                        self._stream.write(part)

    def stop(self) -> None:
        self._cancel_requested.set()
        with self._lock:
            self._close_stream_locked()

    def request_stop(self) -> None:
        self._cancel_requested.set()

    def _close_stream_locked(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
                self._stream_rate = None

    close = stop


class _PiperBackend:
    _EFFECTS = {
        # (bass-emphasis, gain). The effect is a small low-frequency tilt,
        # not a cloned voice or a synthetic recording.
        "optimus_prime": (0.16, 0.96),
        "megatron": (0.12, 0.94),
        "ultron": (0.06, 0.98),
        "Victor": (0.0, 1.0),
    }

    def __init__(self, model_path: str) -> None:
        piper_module = _optional_import("piper.voice", "piper")
        if piper_module is None:
            raise SpeechBackendUnavailable("Piper import failed")
        voice_type = getattr(piper_module, "PiperVoice", None)
        if voice_type is None:
            raise SpeechBackendUnavailable("installed Piper package has no PiperVoice")
        self._voice = voice_type.load(model_path)
        self._stream: Any | None = None
        self._stream_rate: int | None = None
        self._lock = threading.Lock()
        self._bass_state = 0.0
        self._cancel_requested = threading.Event()

    def speak(self, text: str, profile: str, cancel_event: threading.Event) -> None:
        sounddevice = _optional_import("sounddevice")
        if sounddevice is None:
            raise SpeechBackendUnavailable("sounddevice is required for Piper playback")
        self._cancel_requested.clear()
        bass, gain = self._EFFECTS.get(_profile_key(profile), self._EFFECTS["optimus_prime"])
        for chunk in self._voice.synthesize(text):
            if cancel_event.is_set() or self._cancel_requested.is_set():
                return
            data = getattr(chunk, "audio_int16_bytes", None)
            rate = int(getattr(chunk, "sample_rate", 22050))
            if not data:
                continue
            data = self._apply_profile_effect(data, bass, gain)
            bytes_per_chunk = max(2, int(rate * 0.020) * 2)
            for offset in range(0, len(data), bytes_per_chunk):
                if cancel_event.is_set() or self._cancel_requested.is_set():
                    return
                part = data[offset:offset + bytes_per_chunk]
                with self._lock:
                    if self._stream is None or self._stream_rate != rate:
                        self._close_stream_locked()
                        options = {"samplerate": rate, "channels": 1, "dtype": "int16", "blocksize": 0}
                        device = _configured_output_device()
                        if device is not None:
                            options["device"] = device
                        self._stream = sounddevice.RawOutputStream(**options)
                        self._stream.start()
                        self._stream_rate = rate
                    stream = self._stream
                    # The lock covers at most one <=20 ms write, never an
                    # entire Piper synthesis stream.
                    if stream is not None:
                        stream.write(part)

    def request_stop(self) -> None:
        self._cancel_requested.set()

    def stop(self) -> None:
        self._cancel_requested.set()
        with self._lock:
            self._close_stream_locked()

    close = stop

    def _apply_profile_effect(self, data: bytes, bass: float, gain: float) -> bytes:
        if not bass:
            return data
        samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        if not samples.size:
            return data
        low = np.empty_like(samples)
        state = self._bass_state
        for index, value in enumerate(samples):
            state += 0.08 * (value - state)
            low[index] = state
        self._bass_state = state
        processed = np.clip((samples + bass * low) * gain, -32768, 32767)
        return processed.astype(np.int16).tobytes()

    def _close_stream_locked(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            finally:
                self._stream = None
                self._stream_rate = None


class _ElevenLabsBackend:
    def __init__(self, api_key: str, default_voice_id: str) -> None:
        self._api_key = api_key
        self._default_voice_id = default_voice_id
        self._stream: Any | None = None
        self._client: Any | None = None
        self._lock = threading.Lock()
        self._cancel_requested = threading.Event()

    def speak(self, text: str, profile: str, cancel_event: threading.Event) -> None:
        httpx = _optional_import("httpx")
        sounddevice = _optional_import("sounddevice")
        if httpx is None or sounddevice is None:
            raise SpeechBackendUnavailable("httpx and sounddevice are required for ElevenLabs playback")
        voice_id = _configured_elevenlabs_voice(profile) or self._default_voice_id
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream"
        params = {"output_format": "pcm_22050"}
        headers = {"xi-api-key": self._api_key, "accept": "audio/pcm"}
        self._cancel_requested.clear()
        with self._lock:
            if self._client is None:
                self._client = httpx.Client(timeout=60.0)
            client = self._client
        pending_byte = b""
        with client.stream(
            "POST", url, params=params, headers=headers,
            json={"text": text, "model_id": os.getenv("ELEVENLABS_MODEL_ID", "eleven_turbo_v2_5")},
            timeout=60.0,
        ) as response:
            if response.status_code >= 400:
                body = response.read()
                detail = body[:300].decode("utf-8", errors="replace")
                raise SpeechError(f"ElevenLabs API error ({response.status_code}): {detail}")
            with self._lock:
                if self._stream is None:
                    options = {"samplerate": 22050, "channels": 1, "dtype": "int16", "blocksize": 0}
                    device = _configured_output_device()
                    if device is not None:
                        options["device"] = device
                    self._stream = sounddevice.RawOutputStream(**options)
                    self._stream.start()
            for data in response.iter_bytes(880):  # <=20 ms at 22.05 kHz PCM
                if cancel_event.is_set() or self._cancel_requested.is_set():
                    return
                if data:
                    buf = pending_byte + data
                    even_len = len(buf) & ~1
                    pending_byte = buf[even_len:]
                    if even_len:
                        aligned = buf[:even_len]
                        with self._lock:
                            if self._stream is not None:
                                self._stream.write(aligned)

    def stop(self) -> None:
        self._cancel_requested.set()
        with self._lock:
            if self._stream is not None:
                try:
                    self._stream.stop()
                    self._stream.close()
                finally:
                    self._stream = None

    def close(self) -> None:
        self.stop()
        with self._lock:
            if self._client is not None:
                try:
                    self._client.close()
                finally:
                    self._client = None

    def request_stop(self) -> None:
        self._cancel_requested.set()


class _SapiBackend:
    _RATES = {"optimus_prime": -1, "megatron": -1, "ultron": 0, "Victor": 0}
    _PITCHES = {"optimus_prime": -4, "megatron": -5, "ultron": -3, "Victor": 0}

    def __init__(self, win32com_client: Any) -> None:
        pythoncom = _optional_import("pythoncom")
        if pythoncom is None:
            raise SpeechBackendUnavailable("pythoncom is required for Windows SAPI")
        self._pythoncom = pythoncom
        self._owner_thread = threading.get_ident()
        self._com_initialized = False
        self._voice: Any | None = None
        try:
            self._pythoncom.CoInitialize()
            self._com_initialized = True
            self._voice = win32com_client.Dispatch("SAPI.SpVoice")
            # David is a common local Windows English voice with a deep,
            # clear synthetic profile.  Fall back to the system default if it
            # is not installed; users can select another installed voice via
            # VICTOR_SAPI_VOICE.
            configured_voice = os.getenv("VICTOR_SAPI_VOICE", "Microsoft David Desktop").strip().lower()
            if configured_voice:
                voices = self._voice.GetVoices()
                for index in range(voices.Count):
                    candidate = voices.Item(index)
                    if configured_voice in str(candidate.GetDescription()).lower():
                        self._voice.Voice = candidate
                        break
        except Exception:
            self._uninitialize()
            raise
        self._cancel_requested = threading.Event()

    def _assert_owner(self) -> None:
        if threading.get_ident() != self._owner_thread:
            raise SpeechError("SAPI COM may only be used from its owning speech worker")

    def _uninitialize(self) -> None:
        if self._com_initialized:
            self._pythoncom.CoUninitialize()
            self._com_initialized = False

    def speak(self, text: str, profile: str, cancel_event: threading.Event) -> None:
        self._assert_owner()
        if cancel_event.is_set() or self._cancel_requested.is_set():
            return
        key = _profile_key(profile)
        self._cancel_requested.clear()
        self._voice.Rate = self._RATES.get(key, 0)
        self._voice.Volume = 100
        pitch = self._PITCHES.get(key, -1)
        xml = f'<pitch absmiddle="{pitch}">{html.escape(text)}</pitch>'
        # SVSFlagsAsync | SVSFIsXML. All COM calls, including the wait loop,
        # remain on the worker that initialized COM.
        self._voice.Speak(xml, 1 | 8)
        while True:
            if cancel_event.is_set() or self._cancel_requested.is_set():
                self._voice.Speak("", 2)  # SVSFPurgeBeforeSpeak, same thread
                return
            status = self._voice.Status
            if int(getattr(status, "RunningState", 1)) == 1:  # SPRS_DONE
                return
            time.sleep(0.01)

    def stop(self) -> None:
        self._assert_owner()
        self._cancel_requested.set()
        if self._voice is not None:
            self._voice.Speak("", 2)  # SVSFPurgeBeforeSpeak

    def request_stop(self) -> None:
        # No COM call is legal here: FixedVoiceOutput may call this from the
        # interrupting/UI thread. The owning worker observes this event.
        self._cancel_requested.set()

    def close(self) -> None:
        self._assert_owner()
        try:
            if self._voice is not None:
                self._voice.Speak("", 2)
        finally:
            self._uninitialize()


__all__ = [
    "FixedVoiceOutput",
    "SpeechBackend",
    "SpeechError",
    "SpeechBackendUnavailable",
    "chunk_sentences",
]
