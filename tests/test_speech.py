"""Deterministic speech-layer tests; no microphone, model, network, or device."""

import os
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from core.audio_input import LocalSpeechInput
from core import speech as speech_module
from core.speech import FixedVoiceOutput, chunk_sentences


class RecordingBackend:
    def __init__(self):
        self.calls = []
        self.started = threading.Event()
        self.allow = threading.Event()
        self.stopped = threading.Event()

    def speak(self, text, profile, cancel_event):
        self.calls.append((text, profile))
        self.started.set()
        while not self.allow.is_set() and not cancel_event.is_set():
            time.sleep(0.001)
        if cancel_event.is_set():
            self.stopped.set()

    def stop(self):
        self.stopped.set()


class CooperativeBackend(RecordingBackend):
    def request_stop(self):
        # The real stream backends use this non-COM cross-thread signal.
        self.stopped.set()


class FakePythonCom:
    def __init__(self):
        self.initialized = []
        self.uninitialized = []

    def CoInitialize(self):
        self.initialized.append(threading.get_ident())

    def CoUninitialize(self):
        self.uninitialized.append(threading.get_ident())


class FakeSapiVoice:
    def __init__(self):
        self.calls = []
        self.Rate = 0
        self.Volume = 100
        self.Status = SimpleNamespace(RunningState=1)

    def Speak(self, text, flags):
        self.calls.append((threading.get_ident(), text, flags))

    def GetVoices(self):
        return SimpleNamespace(Count=0)


class FakeWin32Client:
    def __init__(self, voice):
        self.voice = voice

    def Dispatch(self, name):
        self.dispatch_thread = threading.get_ident()
        return self.voice


class FakeInputStream:
    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass


class FakeAudioBackend:
    def InputStream(self, **kwargs):
        self.arguments = kwargs
        return FakeInputStream()


class SpeechLayerTests(unittest.TestCase):
    def test_sentence_chunking_is_stable_and_keeps_punctuation(self):
        self.assertEqual(
            chunk_sentences("  Systems ready.  Hold position! Is this safe?  "),
            ["Systems ready.", "Hold position!", "Is this safe?"],
        )

    def test_output_queue_is_nonblocking_bounded_and_interruptible(self):
        backend = RecordingBackend()
        output = FixedVoiceOutput(backend=backend, max_queue_size=2)
        self.addCleanup(output.stop)
        self.assertTrue(output.speak("First sentence. Second sentence."))
        self.assertTrue(backend.started.wait(1.0))
        # The current sentence is not in the queue; the second is. A third
        # sentence cannot be accepted without blocking or partial enqueue.
        self.assertFalse(output.speak("Third sentence. Fourth sentence."))
        output.interrupt()
        self.assertTrue(backend.stopped.wait(1.0))
        self.assertFalse(output.speaking)

    def test_cancel_discards_pending_sentences(self):
        backend = RecordingBackend()
        output = FixedVoiceOutput(backend=backend, max_queue_size=4)
        self.addCleanup(output.stop)
        self.assertTrue(output.speak("First. Second."))
        self.assertTrue(backend.started.wait(1.0))
        output.interrupt()
        backend.allow.set()
        time.sleep(0.05)
        self.assertEqual([call[0] for call in backend.calls], ["First."])

    def test_long_reply_is_grouped_without_silent_sentence_loss(self):
        backend = RecordingBackend()
        backend.allow.set()
        output = FixedVoiceOutput(backend=backend, max_queue_size=2)
        self.addCleanup(output.stop)
        text = " ".join(f"Sentence {index}." for index in range(40))
        self.assertTrue(output.speak(text))
        deadline = time.monotonic() + 1.0
        while not backend.calls and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(backend.calls[0][0], text)

    def test_stream_keeps_echo_gate_open_between_sentence_chunks(self):
        backend = RecordingBackend()
        statuses = []
        output = FixedVoiceOutput(backend=backend, on_status=statuses.append, max_queue_size=4)
        self.addCleanup(output.stop)
        stream_id = output.begin_stream()
        self.assertTrue(output.speak("First.", stream_id=stream_id))
        self.assertTrue(backend.started.wait(1.0))
        backend.allow.set()
        self.assertTrue(output.speak("Second.", stream_id=stream_id))
        output.end_stream(stream_id)
        deadline = time.monotonic() + 1.0
        while len(backend.calls) < 2 and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertEqual([call[0] for call in backend.calls], ["First.", "Second."])
        # There is no idle transition while the producer has an open stream.
        self.assertNotIn("idle", statuses[statuses.index("speaking") + 1:-1] if "speaking" in statuses else [])

    def test_vad_ends_after_quiet_boundary_and_ignores_suppressed_audio(self):
        suppressed = True
        input_layer = LocalSpeechInput(
            is_suppressed=lambda: suppressed,
            frame_ms=50,
            pre_roll_ms=100,
            end_silence_ms=100,
            min_speech_ms=50,
        )
        speech = np.full(800, 0.08, dtype=np.float32)
        silence = np.zeros(800, dtype=np.float32)
        self.assertFalse(input_layer.process_audio(speech))
        self.assertFalse(input_layer.process_audio(silence))
        suppressed = False
        self.assertFalse(input_layer.process_audio(speech))
        self.assertFalse(input_layer.process_audio(silence))
        self.assertTrue(input_layer.process_audio(silence))
        self.assertEqual(input_layer.pending_utterances(), 1)

    def test_adaptive_noise_floor_calibrates_and_accepts_quiet_speech(self):
        input_layer = LocalSpeechInput(frame_ms=20, end_silence_ms=80, min_speech_ms=40)
        initial_floor = input_layer.noise_floor
        quiet_noise = np.full(320, 0.0002, dtype=np.float32)
        for _ in range(12):
            self.assertFalse(input_layer.process_audio(quiet_noise))
        self.assertLess(input_layer.noise_floor, initial_floor)
        quiet_speech = np.full(320, 0.002, dtype=np.float32)
        self.assertFalse(input_layer.process_audio(quiet_speech))
        input_layer.process_audio(quiet_speech)
        ended = [input_layer.process_audio(np.zeros(320, dtype=np.float32)) for _ in range(4)]
        self.assertTrue(ended[-1])
        self.assertEqual(input_layer.pending_utterances(), 1)

    def test_manual_environment_threshold_remains_a_hard_cutoff(self):
        with patch.dict(os.environ, {"VICTOR_MIC_RMS_THRESHOLD": "0.01"}, clear=False):
            input_layer = LocalSpeechInput(frame_ms=20, min_speech_ms=20)
        self.assertEqual(input_layer.effective_threshold, 0.01)
        input_layer.process_audio(np.full(320, 0.002, dtype=np.float32))
        self.assertFalse(input_layer._active)

    def test_brief_dip_keeps_one_utterance_active(self):
        input_layer = LocalSpeechInput(
            frame_ms=20,
            end_silence_ms=80,
            hangover_ms=60,
            min_speech_ms=20,
        )
        speech = np.full(320, 0.05, dtype=np.float32)
        silence = np.zeros(320, dtype=np.float32)
        input_layer.process_audio(speech)
        input_layer.process_audio(silence)
        self.assertTrue(input_layer._active)
        input_layer.process_audio(speech)
        ended_values = [input_layer.process_audio(silence) for _ in range(5)]
        self.assertTrue(any(ended_values))
        self.assertEqual(input_layer.pending_utterances(), 1)

    def test_maximum_utterance_duration_flushes_deterministically(self):
        input_layer = LocalSpeechInput(frame_ms=20, max_utterance_ms=100, min_speech_ms=20)
        speech = np.full(320, 0.05, dtype=np.float32)
        ended = [input_layer.process_audio(speech) for _ in range(5)]
        self.assertTrue(ended[-1])
        self.assertEqual(input_layer.pending_utterances(), 1)

    def test_transcribe_passes_conversational_options_and_filters_noise(self):
        calls = []

        class FakeModel:
            def transcribe(self, samples, **kwargs):
                calls.append(kwargs)
                return [
                    SimpleNamespace(text=" hello ", no_speech_prob=0.01, avg_logprob=-0.1, compression_ratio=1.2),
                    SimpleNamespace(text="noise", no_speech_prob=0.95, avg_logprob=-0.1, compression_ratio=1.2),
                    SimpleNamespace(text="!!!", no_speech_prob=0.01, avg_logprob=-0.1, compression_ratio=1.2),
                ], None

        input_layer = LocalSpeechInput(model="small.en", language="en", task="transcribe", beam_size=4)
        input_layer._model = FakeModel()
        self.assertEqual(input_layer._transcribe(np.zeros(1600, dtype=np.int16)), "hello")
        self.assertEqual(calls[0]["language"], "en")
        self.assertEqual(calls[0]["task"], "transcribe")
        self.assertEqual(calls[0]["beam_size"], 4)
        self.assertFalse(calls[0]["condition_on_previous_text"])
        self.assertFalse(calls[0]["vad_filter"])

    def test_interrupt_is_bounded_for_cooperative_stream_backend(self):
        backend = CooperativeBackend()
        output = FixedVoiceOutput(backend=backend)
        self.addCleanup(output.stop)
        self.assertTrue(output.speak("Interrupt me."))
        self.assertTrue(backend.started.wait(1.0))
        started = time.monotonic()
        output.interrupt()
        self.assertLess(time.monotonic() - started, 0.25)
        self.assertTrue(backend.stopped.wait(1.0))

    def test_sapi_com_is_initialized_and_used_on_one_worker_thread(self):
        pythoncom = FakePythonCom()
        voice = FakeSapiVoice()
        win32 = FakeWin32Client(voice)

        def optional_import(*names):
            if names == ("pythoncom",):
                return pythoncom
            return None

        with patch.object(speech_module, "_optional_import", side_effect=optional_import):
            output = FixedVoiceOutput(backend_factory=lambda: speech_module._SapiBackend(win32))
            self.addCleanup(output.stop)
            self.assertTrue(output.speak("COM affinity check.", profile="optimus_prime"))
            deadline = time.monotonic() + 1.0
            while not voice.calls and time.monotonic() < deadline:
                time.sleep(0.005)
            output.stop()

        self.assertEqual(len(pythoncom.initialized), 1)
        self.assertEqual(pythoncom.initialized, pythoncom.uninitialized)
        self.assertTrue(voice.calls)
        self.assertTrue(all(thread_id == pythoncom.initialized[0] for thread_id, _, _ in voice.calls))
        # The normal utterance uses async XML flags; close/stop uses purge.
        self.assertTrue(any(flags & 1 and flags & 8 for _, _, flags in voice.calls))

    def test_stop_drops_inflight_stt_result(self):
        started = threading.Event()
        release = threading.Event()
        delivered = []

        class BlockingModel:
            def transcribe(self, samples, **kwargs):
                started.set()
                release.wait(1.0)
                return [SimpleNamespace(text="stale result")], None

        layer = LocalSpeechInput(
            on_text=delivered.append,
            audio_backend=FakeAudioBackend(),
            frame_ms=50,
            end_silence_ms=100,
            min_speech_ms=50,
        )
        layer._model = BlockingModel()
        layer.start()
        speech = np.full(800, 100, dtype=np.int16)
        silence = np.zeros(800, dtype=np.int16)
        layer.process_audio(speech)
        layer.process_audio(silence)
        layer.process_audio(silence)
        self.assertTrue(started.wait(1.0))

        stopper = threading.Thread(target=layer.stop)
        stopper.start()
        deadline = time.monotonic() + 1.0
        while not layer._stop_event.is_set() and time.monotonic() < deadline:
            time.sleep(0.005)
        release.set()
        stopper.join(2.0)
        self.assertFalse(delivered)


if __name__ == "__main__":
    unittest.main()
