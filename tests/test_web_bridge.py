import json
import unittest

from interface.web_bridge import VictorWebBridge


class WebBridgeTests(unittest.TestCase):
    def test_state_and_actions_delegate_to_desktop_callbacks(self):
        events = []
        state = {
            "provider": "gemini",
            "link": "ONLINE",
            "status": "listening",
            "subtitle": "Listening",
            "active_character": "optimus_prime",
            "voice": "Charon",
            "input_level": 0.25,
            "output_level": 0.0,
            "input_threshold": 0.18,
            "recognition_state": "listening",
            "window_mode": "maximized",
        }
        bridge = VictorWebBridge(
            state_provider=lambda: state,
            on_ready=lambda: events.append(("ready",)),
            on_send_text=lambda text: events.append(("text", text)),
            on_toggle_mute=lambda: events.append(("mute",)),
            on_interrupt=lambda: events.append(("interrupt",)),
            on_hide=lambda: events.append(("hide",)),
            on_window_mode=lambda mode: events.append(("window", mode)),
            on_voice_profile=lambda profile: events.append(("voice", profile)),
            on_quit=lambda: events.append(("quit",)),
            on_calibrate_mic=lambda: events.append(("calibrate",)),
        )

        self.assertEqual(json.loads(bridge.getState()), state)
        bridge.ready()
        bridge.sendText("  check status  ")
        bridge.sendText("   ")
        bridge.toggleMute()
        bridge.interrupt()
        bridge.hideWindow()
        bridge.setWindowMode("maximized")
        bridge.setVoiceProfile("Victor")
        bridge.calibrateMicrophone()
        bridge.quit()

        self.assertEqual(
            events,
            [
                ("ready",),
                ("text", "check status"),
                ("mute",),
                ("interrupt",),
                ("hide",),
                ("window", "maximized"),
                ("voice", "victor"),
                ("calibrate",),
                ("quit",),
            ],
        )

    def test_calibration_slot_delegates_without_provider_assumptions(self):
        calls = []
        bridge = VictorWebBridge(
            state_provider=lambda: {},
            on_ready=lambda: None,
            on_send_text=lambda text: None,
            on_toggle_mute=lambda: None,
            on_interrupt=lambda: None,
            on_hide=lambda: None,
            on_window_mode=lambda mode: None,
            on_voice_profile=lambda profile: None,
            on_quit=lambda: None,
            on_calibrate_mic=lambda: calls.append("calibrate"),
        )

        bridge.calibrateMicrophone()

        self.assertEqual(calls, ["calibrate"])


if __name__ == "__main__":
    unittest.main()
