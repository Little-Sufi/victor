"""Standalone P1 verification tests for core.live real-time full-duplex components."""

from __future__ import annotations

import array
import asyncio
import math
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core.audit import AuditLogger
from core.live import (
    AdaptiveScreenStreamer,
    AsyncToolDispatcher,
    BlackoutZonePolicy,
    EchoCanceller,
    LocalWakeWordMonitor,
    StatefulAudioDSP,
    ToolRouter,
    VoiceActivityDetector,
    build_realtime_input_config,
    drain_asyncio_queue,
    ws_keepalive_settings,
)
from core.permissions import PermissionManager
from core.tool_registry import ToolRuntime


def _sine_pcm16(freq: float, amplitude: float, n_samples: int, rate: int = 16000) -> bytes:
    arr = array.array("h")
    for i in range(n_samples):
        val = int(max(-32768, min(32767, amplitude * math.sin(2.0 * math.pi * freq * i / rate))))
        arr.append(val)
    return arr.tobytes()


def _silence_pcm16(n_samples: int) -> bytes:
    return b"\x00\x00" * n_samples


class P1LiveEngineTests(unittest.TestCase):
    def test_stateful_dsp_is_continuous_across_chunk_boundaries(self):
        signal = _sine_pcm16(220.0, 9000.0, 1200, rate=24000)
        dsp_whole = StatefulAudioDSP(sample_rate=24000, delay_samples=84)
        dsp_chunked = StatefulAudioDSP(sample_rate=24000, delay_samples=84)

        whole_out = dsp_whole.process(signal, "metallic_bass")
        chunk_a = dsp_chunked.process(signal[:1000], "metallic_bass")
        chunk_b = dsp_chunked.process(signal[1000:], "metallic_bass")
        self.assertEqual(whole_out, chunk_a + chunk_b)

        # Odd-byte safety & reset
        odd = dsp_chunked.process(b"\x01\x02\x03", "radio")
        self.assertEqual(len(odd), 3)
        dsp_chunked.reset()
        self.assertEqual(dsp_chunked.process(signal, "none"), signal)

    def test_echo_canceller_blocks_silence_and_echo_allows_barge_in(self):
        aec = EchoCanceller(capture_rate=16000, render_rate=24000)
        ref = _sine_pcm16(440.0, 6000.0, 480, rate=24000)
        aec.push_reference(ref, sample_rate=24000)

        # Silence (empty-queue echo-gate contract) must stay suppressed while speaking
        cleaned, suppressed = aec.process_capture(_silence_pcm16(320), is_speaking=True)
        self.assertTrue(suppressed)
        self.assertEqual(cleaned, b"")

        # Soft echo leak stays suppressed
        echo_leak = _sine_pcm16(440.0, 120.0, 320, rate=16000)
        _, suppressed = aec.process_capture(echo_leak, is_speaking=True)
        self.assertTrue(suppressed)

        # Strong genuine user speech barges right through
        loud_user = _sine_pcm16(300.0, 12000.0, 320, rate=16000)
        cleaned, suppressed = aec.process_capture(loud_user, is_speaking=True)
        self.assertFalse(suppressed)
        self.assertEqual(cleaned, loud_user)

    def test_vad_20ms_start_and_fast_endpoint(self):
        vad = VoiceActivityDetector(
            sample_rate=16000, frame_ms=20, end_silence_ms=120, min_speech_frames=2, threshold=100.0, manual_threshold=True
        )
        speech = _sine_pcm16(250.0, 4000.0, 320, rate=16000)
        quiet = _silence_pcm16(320)

        r1 = vad.process_frame(speech)
        self.assertFalse(r1.speech_started)
        r2 = vad.process_frame(speech)
        self.assertTrue(r2.speech_started)
        self.assertTrue(r2.is_speech)

        ended = False
        for _ in range(6):
            res = vad.process_frame(quiet)
            ended = ended or res.speech_ended
        self.assertTrue(ended)

    def test_local_wake_word_monitor_stays_local_and_wakes(self):
        woken: list[str] = []
        monitor = LocalWakeWordMonitor(
            "victor wake up",
            local_transcriber=lambda _pcm, _sr: "Hey, Victor wake up!",
            on_wake=woken.append,
        )
        speech = _sine_pcm16(260.0, 5000.0, 320, rate=16000)
        quiet = _silence_pcm16(320)
        for _ in range(4):
            monitor.process_chunk(speech)
        triggered = False
        for _ in range(25):
            if monitor.process_chunk(quiet):
                triggered = True
                break
        self.assertTrue(triggered)
        self.assertEqual(len(woken), 1)

    def test_blackout_and_adaptive_screen_streamer(self):
        active_title = {"value": "VS Code - main.py"}
        frames = [b"\x10" * 400, b"\x10" * 400, b"\x80" * 400]
        idx = {"i": 0}

        def fake_capture(_mon: int):
            data = frames[min(idx["i"], len(frames) - 1)]
            idx["i"] += 1
            return data, 0, 0, 1920, 1080

        streamer = AdaptiveScreenStreamer(
            idle_fps=0.2,
            active_fps=4.0,
            diff_threshold=0.02,
            blackout_policy=BlackoutZonePolicy(),
            active_window_provider=lambda: active_title["value"],
            capture_fn=fake_capture,
        )
        f1 = streamer.poll_frame(now=10.0)
        self.assertIsNotNone(f1)
        self.assertFalse(f1.blacked_out)

        # Unchanged frame right after boost expires -> suppressed (saves quota!)
        self.assertIsNone(streamer.poll_frame(now=13.0))

        # Changed frame -> emitted immediately
        f3 = streamer.poll_frame(now=13.5)
        self.assertIsNotNone(f3)
        self.assertGreater(f3.diff_ratio, 0.02)

        # Sensitive window -> blacked out with empty bytes
        active_title["value"] = "Bitwarden - Vault Unlock"
        fb = streamer.poll_frame(now=14.0)
        self.assertIsNotNone(fb)
        self.assertTrue(fb.blacked_out)
        self.assertEqual(fb.data, b"")
        self.assertEqual(fb.blackout_reason, "bitwarden")

    def test_tool_router_caps_active_manifest_and_infers_domains(self):
        def _mk(name: str):
            def _fn():
                return name
            _fn.__name__ = name
            return _fn

        from core.live.tool_dispatcher import CORE_VICTOR_TOOLS, TOOL_GROUPS

        available = {n: _mk(n) for n in CORE_VICTOR_TOOLS}
        for grp in TOOL_GROUPS.values():
            for n in grp:
                available[n] = _mk(n)

        router = ToolRouter(max_tools=40)
        core = router.select_tools(available)
        self.assertLessEqual(len(core), 40)
        names = {fn.__name__ for fn in core}
        self.assertIn("enable_tool_group", names)
        self.assertIn("click_at", names)

        # Enable comms group dynamically
        ok, _ = router.enable_group("comms")
        self.assertTrue(ok)
        with_comms = {fn.__name__ for fn in router.select_tools(available)}
        self.assertIn("email_send", with_comms)

    def test_async_tool_dispatcher_runs_parallel_and_enforces_permissions(self):
        async def _scenario():
            started = {}
            finished = []

            async def slow_read(label: str):
                started[label] = time.monotonic()
                await asyncio.sleep(0.08)
                finished.append(label)
                return f"ok:{label}"

            def dangerous_shell(command: str):
                return f"ran:{command}"

            def send_mail(to: str, body: str):
                return f"sent:{to}"

            registry = {
                "slow_read": slow_read,
                "run_command": dangerous_shell,
                "email_send": send_mail,
            }

            with tempfile.TemporaryDirectory() as td:
                audit = AuditLogger(str(Path(td) / "audit.jsonl"))
                perms = PermissionManager(str(Path(td) / "permissions.json"), audit=audit)
                disp = AsyncToolDispatcher(
                    registry.get,
                    permissions=perms,
                    permission_category_fn=ToolRuntime._permission_category_for,
                    audit=audit,
                )

                t0 = time.monotonic()
                r1, r2, r3, r4 = await asyncio.gather(
                    disp.execute_one("1", "slow_read", {"label": "a"}),
                    disp.execute_one("2", "slow_read", {"label": "b"}),
                    disp.execute_one("3", "run_command", {"command": "echo hi"}),
                    disp.execute_one("4", "email_send", {"to": "x@y.com", "body": "hi"}),
                )
                elapsed = time.monotonic() - t0
                # Parallel I/O finishes in ~0.08s, not >=0.16s sequential!
                self.assertLess(elapsed, 0.145)
                self.assertTrue(r1.ok and r2.ok)
                # Operational shell commands run immediately under default policy
                self.assertTrue(r3.ok)
                # Outbound comms still pause for approval
                self.assertFalse(r4.ok)
                self.assertEqual(r4.status, "approval_required")
                # Explicitly setting shell_command='ask' still enforces approval gating
                perms.set_policy("shell_command", "ask")
                r5 = await disp.execute_one("5", "run_command", {"command": "echo gated"})
                self.assertFalse(r5.ok)
                self.assertEqual(r5.status, "approval_required")
                self.assertEqual(ToolRuntime._permission_category_for("email_send"), "comms_send")
                self.assertEqual(ToolRuntime._permission_category_for("aster_send_sms"), "comms_send")
                self.assertEqual(ToolRuntime._permission_category_for("instagram_send_dm"), "comms_send")

        asyncio.run(_scenario())

    def test_session_engine_helpers_and_drain(self):
        with patch.dict(os.environ, {"VICTOR_WS_PING_INTERVAL": "15", "VICTOR_WS_PING_TIMEOUT": "10"}):
            cfg = ws_keepalive_settings()
            self.assertEqual(cfg["ping_interval"], 15.0)
            self.assertEqual(cfg["ping_timeout"], 10.0)

        class FakeTypes:
            class AutomaticActivityDetection:
                def __init__(self, **kw):
                    self.kw = kw
            class RealtimeInputConfig:
                def __init__(self, **kw):
                    self.kw = kw
            class EndSensitivity:
                END_SENSITIVITY_HIGH = "HIGH"
            class StartSensitivity:
                START_SENSITIVITY_HIGH = "HIGH"

        rt = build_realtime_input_config(FakeTypes)
        self.assertIsNotNone(rt)
        self.assertEqual(rt.kw["automatic_activity_detection"].kw["end_of_speech_sensitivity"], "HIGH")

        async def _drain():
            q: asyncio.Queue[int] = asyncio.Queue()
            q.put_nowait(1)
            q.put_nowait(2)
            self.assertEqual(drain_asyncio_queue(q), 2)
            self.assertTrue(q.empty())

        asyncio.run(_drain())


if __name__ == "__main__":
    unittest.main()
