"""Audio and reconnection regressions, using synthetic PCM and Live messages."""
import asyncio
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from core.gemini_live import VictorLiveAgent
from core.voice_profiles import resolve_voice_profile


class LiveInteractionTests(unittest.IsolatedAsyncioTestCase):
    def make_agent(self):
        agent = VictorLiveAgent(initialize_client=False)
        agent.is_running = True
        agent.loop = asyncio.get_running_loop()
        agent.audio_in_queue = asyncio.Queue(maxsize=8)
        agent.audio_out_queue = asyncio.Queue()
        agent.stop_event = asyncio.Event()
        agent.memory_store = Mock()
        self.addCleanup(setattr, agent, 'is_running', False)
        return agent

    async def test_speech_silence_and_second_turn_reach_live_vad(self):
        agent = self.make_agent()
        speech = np.full(1024, 1000, dtype=np.int16).tobytes()
        silence = bytes(2048)
        for frame in [speech, silence, speech, silence]:
            agent._mic_callback(frame, 1024, None, None)
            await asyncio.sleep(0)
        self.assertEqual(agent.audio_in_queue.qsize(), 4, 'VAD must receive the silence ending each utterance')
        received = [agent.audio_in_queue.get_nowait() for _ in range(4)]
        self.assertEqual(received[1], silence)
        self.assertEqual(received[3], silence)
        self.assertNotEqual(received[0], silence)

    async def test_echo_gate_then_input_reopens(self):
        agent = self.make_agent()
        speech = np.full(1024, 1000, dtype=np.int16).tobytes()
        agent.is_speaking = True
        agent._mic_callback(speech, 1024, None, None)
        await asyncio.sleep(0)
        self.assertTrue(agent.audio_in_queue.empty())
        agent.is_speaking = False
        agent._audio_suppression_until = time.monotonic() + 5
        agent._mic_callback(speech, 1024, None, None)
        await asyncio.sleep(0)
        self.assertTrue(agent.audio_in_queue.empty())
        agent._audio_suppression_until = 0
        agent._mic_callback(speech, 1024, None, None)
        await asyncio.sleep(0)
        self.assertFalse(agent.audio_in_queue.empty())

    async def test_live_mic_uses_adaptive_cutoff_and_manual_override(self):
        agent = self.make_agent()
        self.assertGreaterEqual(agent.mic_voice_threshold, 35.0)
        if not agent._mic_threshold_manual:
            before = agent.mic_voice_threshold
            agent.calibrate_microphone()
            self.assertLessEqual(agent.mic_voice_threshold, before + 1.0)

    async def test_quiet_tail_queues_explicit_audio_stream_end(self):
        agent = self.make_agent()
        agent._silence_tail_limit = 2
        agent._ensure_mic_active = lambda: None
        calls = []

        class Session:
            async def send_realtime_input(self, **kwargs):
                calls.append(kwargs)
                if kwargs.get("audio_stream_end"):
                    agent.is_running = False

        session = Session()
        agent.session = session
        sender = asyncio.create_task(agent._send_audio(session))
        speech = np.full(512, 1000, dtype=np.int16).tobytes()
        silence = bytes(1024)
        for frame in [speech, silence, silence]:
            agent._mic_callback(frame, 512, None, None)
            await asyncio.sleep(0)
        await asyncio.wait_for(sender, timeout=0.5)
        self.assertEqual(len([call for call in calls if "audio" in call]), 3)
        self.assertEqual(len([call for call in calls if call.get("audio_stream_end")]), 1)

    async def test_playback_stays_echo_gated_across_network_gap_until_turn_and_write_finish(self):
        agent = self.make_agent()
        agent.audio_out_queue = asyncio.Queue(maxsize=2)

        class Speaker:
            def __init__(self):
                self.writes = []

            def write(self, data):
                self.writes.append(data)

        agent.speaker_stream = Speaker()
        agent._model_turn_active = True
        playback = asyncio.create_task(agent._play_audio_loop())
        await agent.audio_out_queue.put((np.ones(240, dtype=np.int16) * 500).tobytes())
        await asyncio.sleep(0.12)
        self.assertTrue(agent.is_speaking, 'a network gap must not reopen the echo gate')
        self.assertGreater(agent.output_level, 0.0, 'PCM level is updated from actual output audio')
        agent._model_turn_active = False
        agent._maybe_finish_playback()
        await asyncio.sleep(0.02)
        self.assertFalse(agent.is_speaking, 'idle follows turn completion and physical write drain')
        playback.cancel()
        await asyncio.gather(playback, return_exceptions=True)

    async def test_output_queue_backpressure_preserves_all_chunks(self):
        agent = self.make_agent()
        agent.audio_out_queue = asyncio.Queue(maxsize=2)
        agent.speaker_stream = SimpleNamespace(write=lambda data: None)
        agent.audio_dsp_effect = "none"
        chunks = [bytes([index % 251, 0]) * 120 for index in range(12)]
        written = []
        agent._write_speaker = lambda data: written.append(data)
        stop = asyncio.Event()

        class Session:
            async def receive(self):
                for chunk in chunks:
                    yield SimpleNamespace(
                        go_away=None,
                        session_resumption_update=None,
                        tool_call=None,
                        server_content=SimpleNamespace(
                            interrupted=False,
                            input_transcription=None,
                            output_transcription=None,
                            model_turn=SimpleNamespace(
                                parts=[SimpleNamespace(text=None, inline_data=SimpleNamespace(data=chunk))]
                            ),
                            turn_complete=False,
                        ),
                    )
                yield SimpleNamespace(
                    go_away=None,
                    session_resumption_update=None,
                    tool_call=None,
                    server_content=SimpleNamespace(
                        interrupted=False,
                        input_transcription=None,
                        output_transcription=None,
                        model_turn=None,
                        turn_complete=True,
                    ),
                )
                await stop.wait()

        playback = asyncio.create_task(agent._play_audio_loop())
        receiver = asyncio.create_task(agent._receive_loop(Session()))
        await asyncio.sleep(0.05)
        await agent.audio_out_queue.join()
        # ``join`` can return before the receiver has enqueued its first
        # bounded batch when the event loop is busy with another test. Wait
        # for the producer's complete deterministic fixture as well.
        deadline = asyncio.get_running_loop().time() + 1.0
        while len(written) < len(chunks) and asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(0.005)
        self.assertEqual(written, chunks, 'bounded output uses backpressure rather than dropping audio')
        agent.is_running = False
        stop.set()
        await asyncio.gather(receiver, return_exceptions=True)
        playback.cancel()
        await asyncio.gather(playback, return_exceptions=True)

    async def test_stop_latches_discard_through_late_transcription_and_next_text_turn(self):
        agent = self.make_agent()
        agent._model_turn_active = True
        agent.interrupt_output()
        await asyncio.sleep(0)
        self.assertTrue(agent._discard_response_audio)

        late_chunk = b"late audio"

        class LateSession:
            async def receive(self):
                yield SimpleNamespace(
                    go_away=None,
                    session_resumption_update=None,
                    tool_call=None,
                    server_content=SimpleNamespace(
                        interrupted=False,
                        input_transcription=SimpleNamespace(text="late input"),
                        output_transcription=None,
                        model_turn=SimpleNamespace(
                            parts=[SimpleNamespace(text=None, inline_data=SimpleNamespace(data=late_chunk))]
                        ),
                        turn_complete=True,
                    ),
                )
                agent.is_running = False

        await agent._receive_loop(LateSession())
        self.assertTrue(agent._discard_response_audio)
        self.assertTrue(agent.audio_out_queue.empty(), 'late audio from the stopped turn is discarded')

        sent = []

        class Session:
            async def send_client_content(self, **kwargs):
                sent.append(kwargs["turns"].parts[0].text)

        agent.is_running = True
        agent.session = Session()
        await agent._send_text_live("next turn")
        self.assertEqual(sent, ["next turn"])
        self.assertFalse(agent._discard_response_audio)

    async def test_typed_commands_wait_for_turn_drain_and_keep_order(self):
        agent = self.make_agent()
        sent = []

        class Session:
            async def send_client_content(self, **kwargs):
                sent.append(kwargs["turns"].parts[0].text)

        agent.session = Session()
        agent._model_turn_active = True
        agent.send_text("first")
        agent.send_text("second")
        self.assertEqual(sent, [])
        agent._model_turn_active = False
        agent.is_speaking = False
        await agent._flush_pending_text_after_turn()
        self.assertEqual(sent, ["first", "second"])

    async def test_goaway_exits_receiver_for_clean_reconnect(self):
        agent = self.make_agent()
        entered = asyncio.Event()
        blocked = asyncio.Event()

        class Session:
            async def receive(self):
                entered.set()
                yield SimpleNamespace(go_away=object(), session_resumption_update=None,
                                      server_content=None, tool_call=None)
                await blocked.wait()

        receiver = asyncio.create_task(agent._receive_loop(Session()))
        await entered.wait()
        try:
            await asyncio.wait_for(asyncio.shield(receiver), timeout=0.3)
        except asyncio.TimeoutError:
            self.fail('GoAway must end the receiver promptly for a clean reconnect')
        self.assertTrue(agent.is_running, 'GoAway reconnects; it does not stop the assistant')

    async def test_named_voice_profiles_select_distinct_supported_bases(self):
        agent = self.make_agent()
        agent.is_running = False
        agent.loop = None
        agent.set_voice_persona("optimus_prime", dsp_effect="metallic_bass")
        self.assertEqual(agent.voice_name, "Charon")
        self.assertEqual(agent.active_character, "optimus_prime")
        agent.set_voice_persona("megatron", dsp_effect="metallic_bass")
        self.assertEqual(agent.voice_name, "Fenrir")
        self.assertEqual(agent.active_character, "megatron")
        agent.set_voice_persona("ultron", dsp_effect="radio")
        self.assertEqual(agent.voice_name, "Fenrir")
        self.assertEqual(agent.audio_dsp_effect, "radio")
        agent.set_voice_persona("Victor", dsp_effect="none")
        self.assertEqual(agent.voice_name, "Fenrir")
        self.assertEqual(agent.active_character, "Victor")

    def test_optimus_profile_requests_deep_alpha_leader_delivery(self):
        key, profile = resolve_voice_profile("alpha_male")
        self.assertEqual(key, "optimus_prime")
        self.assertEqual(profile["provider_voice"], "Charon")
        self.assertEqual(profile["dsp"], "metallic_bass")
        self.assertIn("alpha-leader", profile["tone"])


class HibernationTests(unittest.TestCase):
    """Hibernation gates every response except the wake phrase or an auto-wake."""

    def setUp(self):
        self.agent = VictorLiveAgent(initialize_client=False)
        self.agent.is_running = True

    def test_wake_phrase_matching_tolerates_filler_and_case(self):
        phrase = self.agent.wake_phrase
        self.assertTrue(self.agent._matches_wake_phrase("Victor, wake up!"))
        self.assertTrue(self.agent._matches_wake_phrase("HEY VICTOR — WAKE UP"))
        self.assertTrue(self.agent._matches_wake_phrase(phrase))
        self.assertTrue(self.agent._matches_wake_phrase("okay victor wake up now"))
        self.assertFalse(self.agent._matches_wake_phrase("tell me a joke"))
        self.assertFalse(self.agent._matches_wake_phrase(""))
        self.assertFalse(self.agent._matches_wake_phrase(None))

    def test_hibernate_blocks_typed_commands_but_wake_phrase_wakes(self):
        self.agent.loop = Mock()
        self.agent.hibernate()
        self.assertTrue(self.agent.is_hibernating)
        self.assertFalse(self.agent.send_text("open notepad"))
        self.agent.loop = Mock()
        self.assertTrue(self.agent.send_text("Victor wake up"))
        self.assertFalse(self.agent.is_hibernating)

    def test_hibernation_suppresses_model_audio_and_tools(self):
        agent = self.agent
        agent.audio_out_queue = asyncio.Queue()
        tool_calls = []

        class Session:
            async def receive(self):
                yield SimpleNamespace(
                    go_away=None, session_resumption_update=None, tool_call=None,
                    server_content=SimpleNamespace(
                        interrupted=False,
                        input_transcription=SimpleNamespace(text="delete system32"),
                        output_transcription=SimpleNamespace(text="sure"),
                        model_turn=SimpleNamespace(
                            parts=[SimpleNamespace(text=None, inline_data=SimpleNamespace(data=b"audio"))]
                        ),
                        turn_complete=False,
                    ),
                )
                yield SimpleNamespace(
                    go_away=None, session_resumption_update=None,
                    tool_call=SimpleNamespace(
                        function_calls=[SimpleNamespace(id="1", name="kill_process", args={})],
                    ),
                    server_content=None,
                )
                agent.is_running = False

            async def send_tool_response(self, function_responses):
                tool_calls.append(function_responses)

        def fake_kill():
            tool_calls.append("EXECUTED")
            return "killed"

        agent.kill_process = fake_kill
        agent.hibernate()
        asyncio.run(agent._receive_loop(Session()))
        self.assertTrue(agent.audio_out_queue.empty(), "audio is suppressed while hibernating")
        self.assertNotIn("EXECUTED", tool_calls, "tools are not executed while hibernating")
        self.assertTrue(any(isinstance(r, list) for r in tool_calls), "tool call is acknowledged")

    def test_wake_phrase_in_transcription_wakes_and_allows_response(self):
        agent = self.agent
        agent.audio_out_queue = asyncio.Queue()
        agent._sleep_until = time.monotonic() + 999

        class Session:
            async def receive(self):
                yield SimpleNamespace(
                    go_away=None, session_resumption_update=None, tool_call=None,
                    server_content=SimpleNamespace(
                        interrupted=False,
                        input_transcription=SimpleNamespace(text="Victor wake up"),
                        output_transcription=None,
                        model_turn=SimpleNamespace(
                            parts=[SimpleNamespace(text=None, inline_data=SimpleNamespace(data=b"awake"))]
                        ),
                        turn_complete=False,
                    ),
                )
                agent.is_running = False

        agent.hibernate()
        self.assertTrue(agent.is_hibernating)
        asyncio.run(agent._receive_loop(Session()))
        self.assertFalse(agent.is_hibernating)
        self.assertIsNone(agent._sleep_until)
        self.assertFalse(agent.audio_out_queue.empty(), "the post-wake response plays normally")

    def test_timed_sleep_auto_wakes_via_timer(self):
        agent = self.agent
        agent.sleep_for(1)
        self.assertTrue(agent.is_hibernating)
        self.assertIsNotNone(agent._sleep_until)
        self.assertIsNotNone(agent._hibernate_timer)
        deadline = time.monotonic() + 2.0
        while agent.is_hibernating and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(agent.is_hibernating, "timed sleep wakes automatically")
        self.assertIsNone(agent._sleep_until)

    def test_wake_up_cancels_timed_sleep(self):
        agent = self.agent
        agent.sleep_for(60)
        self.assertTrue(agent.is_hibernating)
        self.assertEqual(agent.wake_up(reason="manual"), "Online, Sir. Standing by.")
        self.assertFalse(agent.is_hibernating)
        self.assertIsNone(agent._sleep_until)
        self.assertIsNone(agent._hibernate_timer)
        self.assertIn("already online", agent.wake_up())


if __name__ == '__main__':
    unittest.main()


if __name__ == '__main__':
    unittest.main()
