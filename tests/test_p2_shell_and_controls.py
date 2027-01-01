"""Standalone P2 verification tests: InputArbiter, UsageMeter, DotProactiveEngine, OverlayState, WebBridge."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from core.dot_engine import DotProactiveEngine
from core.input_arbiter import ACTION_SPEED_PROFILES, InputArbiter
from core.live.tool_dispatcher import AsyncToolDispatcher
from core.usage_meter import UsageMeter
from interface.overlay_window import OverlayState
from interface.web_bridge import VictorWebBridge


class P2ShellAndControlsTests(unittest.TestCase):
    def test_input_arbiter_yield_synthetic_and_double_esc(self):
        events: list[str] = []
        arb = InputArbiter(
            mouse_yield_px=15.0,
            on_yield=lambda r: events.append(f"yield:{r}"),
            on_resume=lambda: events.append("resume"),
            on_emergency_stop=lambda: events.append("estop"),
            on_release_keys=lambda: events.append("release"),
            on_toggle_shell=lambda: events.append("toggle_shell"),
            on_toggle_input_mode=lambda: events.append("toggle_mode"),
        )

        # Synthetic window prevents self-preemption
        arb.mark_synthetic_input(0.5, now=10.0)
        self.assertFalse(arb.handle_pointer_move(0, 0, agent_active=True, now=10.1))
        self.assertFalse(arb.handle_pointer_move(200, 200, agent_active=True, now=10.2))
        self.assertFalse(arb.is_paused)

        # Real physical mouse motion yields control and releases keys
        self.assertTrue(arb.handle_pointer_move(260, 200, agent_active=True, now=11.0))
        self.assertTrue(arb.is_paused)
        self.assertIn("release", events)
        arb.resume()
        self.assertFalse(arb.is_paused)
        self.assertIn("resume", events)

        # Single Escape does NOT abort; double Escape within 1s triggers emergency stop
        self.assertIsNone(arb.handle_key_event("esc", agent_active=False, now=20.0))
        self.assertEqual(arb.handle_key_event("esc", agent_active=False, now=20.5), "emergency_stop")
        self.assertIn("estop", events)
        self.assertEqual(arb.snapshot().emergency_stops, 1)

        # Ctrl+D toggles Voice <-> Typing
        arb.handle_key_event("ctrl", is_press=True, agent_active=False, now=25.0)
        self.assertEqual(arb.handle_key_event("d", is_press=True, agent_active=False, now=25.1), "toggle_input_mode")
        arb.handle_key_event("ctrl", is_press=False, agent_active=False, now=25.2)

        # Action speed tiers & focus modes
        self.assertEqual(arb.set_action_speed("fast"), "fast")
        self.assertEqual(arb.speed_profile()["move_duration"], ACTION_SPEED_PROFILES["fast"]["move_duration"])
        self.assertEqual(arb.set_focus_mode("always"), "always")

    def test_async_dispatcher_honors_input_arbiter_pause(self):
        async def _run():
            arb = InputArbiter()
            arb.yield_to_user("User moved mouse")
            called = {"yes": False}

            def click_at(x: float, y: float):
                called["yes"] = True
                return "clicked"

            disp = AsyncToolDispatcher({"click_at": click_at}.get)
            disp.input_arbiter = arb
            rec = await disp.execute_one("1", "click_at", {"x": 0.5, "y": 0.5})
            self.assertFalse(rec.ok)
            self.assertEqual(rec.status, "paused_user_control")
            self.assertFalse(called["yes"])

            arb.resume()
            rec2 = await disp.execute_one("2", "click_at", {"x": 0.5, "y": 0.5})
            self.assertTrue(rec2.ok)
            self.assertTrue(called["yes"])

        asyncio.run(_run())

    def test_usage_meter_milestones_and_pause(self):
        notices = []
        with tempfile.TemporaryDirectory() as td:
            meter = UsageMeter(
                str(Path(td) / "usage.json"),
                weekly_budget_usd=1.0,
                pause_pct=50.0,
                on_notice=notices.append,
            )
            meter.record_audio_out(300.0)  # 300 * 0.002 = $0.60 -> 60%
            self.assertTrue(meter.should_pause())
            self.assertTrue(any(n["level"] == "pause" for n in notices))
            meter.acknowledge_pause()
            self.assertFalse(meter.should_pause())
            snap = meter.snapshot()
            self.assertGreaterEqual(snap["usage_pct"], 50.0)

    def test_dot_proactive_engine_persistence_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as td:
            path = str(Path(td) / "dot.json")
            dot = DotProactiveEngine(path)
            amb = dot.detect_ambiguity("delete all")
            self.assertIsNotNone(amb)
            self.assertIsNone(dot.detect_ambiguity("open firefox and navigate to example.com"))

            goal = dot.add_goal("Check daily error logs", details="Read-only morning check", next_check_s=60.0)
            q = dot.ask_clarification("Include warnings too?", options=["Errors only", "Include warnings"], goal_id=goal["id"])
            self.assertEqual(len(dot.pending_questions()), 1)

            dot.answer_question(q["id"], "Errors only")
            self.assertEqual(len(dot.pending_questions()), 0)
            dot.set_custom_instructions("Use Thunderbird for mail.")

            # Reload persists across restarts
            dot2 = DotProactiveEngine(path)
            self.assertEqual(dot2.get_custom_instructions(), "Use Thunderbird for mail.")
            self.assertEqual(len(dot2.active_goals()), 1)
            due = dot2.run_proactive_tick(now=goal["next_check_at"] + 5.0)
            self.assertEqual(len(due), 1)

    def test_overlay_state_annotations_ttl_and_cursor(self):
        ov = OverlayState()
        pt = ov.point(0.5, 0.5, label="Click here", ttl_s=2.0, now=10.0)
        ov.draw("arrow", 0.1, 0.1, 0.4, 0.4, ttl_s=5.0, now=10.0)
        nt = ov.note(0.2, 0.3, "Pinned note", pinned=True, now=10.0)
        ov.set_cursor(0.5, 0.5, state="clicking", label="VICTOR", now=10.0)

        snap = ov.snapshot(now=11.0)
        self.assertEqual(len(snap["items"]), 3)
        self.assertTrue(snap["cursor"]["visible"])

        # After point expires, arrow + pinned note remain
        snap2 = ov.snapshot(now=12.5)
        ids = {i["id"] for i in snap2["items"]}
        self.assertNotIn(pt["id"], ids)
        self.assertIn(nt["id"], ids)

        self.assertEqual(ov.clear(nt["id"]), 1)
        ov.clear()
        self.assertEqual(len(ov.snapshot(now=12.5)["items"]), 0)
        self.assertFalse(ov.snapshot(now=12.5)["cursor"]["visible"])

    def test_web_bridge_p2_slots(self):
        calls = []
        bridge = VictorWebBridge(
            state_provider=lambda: {"status": "idle"},
            on_ready=lambda: calls.append("ready"),
            on_send_text=lambda t: calls.append(("send", t)),
            on_toggle_mute=lambda: calls.append("mute"),
            on_interrupt=lambda: calls.append("stop"),
            on_hide=lambda: calls.append("hide"),
            on_window_mode=lambda m: calls.append(("mode", m)),
            on_voice_profile=lambda p: calls.append(("voice", p)),
            on_quit=lambda: calls.append("quit"),
            on_set_action_speed=lambda s: calls.append(("speed", s)),
            on_set_focus_mode=lambda f: calls.append(("focus", f)),
            on_resume_control=lambda: calls.append("resume"),
            on_answer_dot_question=lambda qid, a: calls.append(("answer", qid, a)),
            on_add_dot_goal=lambda g: calls.append(("goal", g)),
            on_ack_usage_pause=lambda: calls.append("ack"),
            on_save_custom_instructions=lambda t: calls.append(("instr", t)),
            on_clear_overlay=lambda: calls.append("clear_overlay"),
        )
        self.assertEqual(json.loads(bridge.getState())["status"], "idle")
        bridge.setActionSpeed("fast")
        bridge.setFocusMode("always")
        bridge.resumeControl()
        bridge.answerDotQuestion("q1", "Yes")
        bridge.addDotGoal("Monitor builds")
        bridge.ackUsagePause()
        bridge.saveCustomInstructions("Concise replies")
        bridge.clearOverlay()
        self.assertIn(("speed", "fast"), calls)
        self.assertIn(("focus", "always"), calls)
        self.assertIn("resume", calls)
        self.assertIn(("answer", "q1", "Yes"), calls)
        self.assertIn(("goal", "Monitor builds"), calls)
        self.assertIn("ack", calls)
        self.assertIn(("instr", "Concise replies"), calls)
        self.assertIn("clear_overlay", calls)


if __name__ == "__main__":
    unittest.main()
