"""Offline provider-streaming tests using deterministic fake HTTP sessions."""

import asyncio
import os
import queue
import threading
import time
import unittest
from unittest.mock import patch

from core.provider_bridge import TextProviderBridge


class FakeResponse:
    def __init__(self, lines, on_line=None):
        self.status_code = 200
        self._lines = lines
        self._on_line = on_line
        self.text = ""

    async def aiter_lines(self):
        for line in self._lines:
            if self._on_line:
                self._on_line(line)
            await asyncio.sleep(0)
            yield line


class FakeStream:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.requests = []

    def stream(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        return FakeStream(next(self.responses))


class Memory:
    def recall(self, text, limit=5):
        return []

    def record_turn(self, role, text):
        pass


class ProviderStreamingTests(unittest.TestCase):
    def make_bridge(self, subtitles=None):
        with patch.dict(os.environ, {"VICTOR_TEXT_VOICE_ENABLED": "0"}):
            bridge = TextProviderBridge("openai", on_subtitle_change=(subtitles if subtitles is not None else []).append)
        bridge.runtime.memory = Memory()
        bridge.runtime.openai_tools = lambda: [{"type": "function", "function": {"name": "demo"}}]
        return bridge

    def test_first_sentence_is_visible_before_sse_done(self):
        subtitles = []
        done_seen = []

        def mark_done(line):
            if line == "data: [DONE]":
                done_seen.append(True)

        response = FakeResponse([
            'data: {"choices":[{"delta":{"content":"First sentence."}}]}',
            'data: {"choices":[{"delta":{"content":" Final tail."}}]}',
            "data: [DONE]",
        ], mark_done)
        client = FakeClient([response])
        bridge = self.make_bridge(subtitles)
        bridge.voice_output.interrupt()
        try:
            with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "VICTOR_TEXT_VOICE_ENABLED": "0"}):
                result = asyncio.run(bridge.ask("hello", client=client))
            self.assertEqual(result, "First sentence. Final tail.")
            self.assertTrue(subtitles)
            self.assertTrue(done_seen)
            self.assertLess(subtitles.index("VICTOR: First sentence."), len(subtitles) - 1)
            self.assertEqual(subtitles[-1], "VICTOR: First sentence. Final tail.")
        finally:
            bridge.stop()

    def test_fragmented_tool_call_executes_once_then_streams_final_reply(self):
        calls = []
        first = FakeResponse([
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"demo","arguments":"{\\"x\\":"}}]}}]}',
            'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"1}"}}]}}]}',
            "data: [DONE]",
        ])
        second = FakeResponse([
            'data: {"choices":[{"delta":{"content":"Tool result is ready."}}]}',
            "data: [DONE]",
        ])
        bridge = self.make_bridge()

        async def execute(name, args):
            calls.append((name, args))
            return "ok"

        bridge.runtime.execute = execute
        try:
            with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key", "VICTOR_TEXT_VOICE_ENABLED": "0"}):
                result = asyncio.run(bridge.ask("use tool", client=FakeClient([first, second])))
            self.assertEqual(result, "Tool result is ready.")
            self.assertEqual(calls, [("demo", {"x": 1})])
        finally:
            bridge.stop()

    def test_history_trim_preserves_initial_system_and_complete_tool_group(self):
        bridge = self.make_bridge()
        try:
            bridge.history.extend([
                {"role": "user", "content": "old"},
                {"role": "assistant", "content": "call", "tool_calls": [{"id": "1"}]},
                {"role": "tool", "tool_call_id": "1", "content": "old result"},
                {"role": "user", "content": "new"},
                {"role": "assistant", "content": "new result"},
            ])
            result = bridge._trimmed_history(limit=4)
            self.assertEqual(result[0]["role"], "system")
            self.assertEqual(result[-2]["role"], "user")
            self.assertEqual(result[-1]["role"], "assistant")
        finally:
            bridge.stop()

    def test_send_text_is_fifo_and_reports_a_full_queue(self):
        bridge = self.make_bridge()
        bridge._ensure_worker = lambda: None
        bridge._request_queue = queue.Queue(maxsize=2)
        try:
            self.assertTrue(bridge.send_text("one"))
            self.assertTrue(bridge.send_text("two"))
            self.assertFalse(bridge.send_text("three"))
            first = bridge._request_queue.get_nowait()
            second = bridge._request_queue.get_nowait()
            self.assertEqual([first.text, second.text], ["one", "two"])
        finally:
            bridge.stop()

    def test_stop_suppresses_late_stream_content(self):
        release = threading.Event()
        subtitles = []

        class LateResponse(FakeResponse):
            async def aiter_lines(self):
                yield 'data: {"choices":[{"delta":{"content":"Before stop."}}]}'
                while not release.is_set():
                    await asyncio.sleep(0.005)
                yield 'data: {"choices":[{"delta":{"content":" Late content."}}]}'
                yield "data: [DONE]"

        bridge = self.make_bridge(subtitles)
        bridge.runtime.memory = Memory()
        result_holder = []

        def run():
            with patch.dict(os.environ, {"OPENAI_API_KEY": "test-key"}):
                result_holder.append(asyncio.run(bridge.ask("stop me", client=FakeClient([LateResponse([])]))))

        # Replace the response after construction so the fake can coordinate
        # the late event without using a network or timer.
        worker = threading.Thread(target=run)
        worker.start()
        deadline = time.monotonic() + 1.0
        while not subtitles and time.monotonic() < deadline:
            time.sleep(0.005)
        bridge.stop()
        release.set()
        worker.join(1.0)
        self.assertTrue(all("Late content" not in item for item in subtitles))


if __name__ == "__main__":
    unittest.main()
