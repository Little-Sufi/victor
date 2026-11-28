import os
import sys
import unittest
from unittest.mock import MagicMock, patch
import pytest

from core.gemini_live import VictorLiveAgent


class TestAppControlAndTruthfulness(unittest.TestCase):
    def setUp(self):
        # Create an agent instance without initializing Live WebSocket client
        self.agent = VictorLiveAgent(initialize_client=False)

    def test_open_application_empty_name(self):
        result = self.agent.open_application("")
        self.assertIn("cannot be empty", result.lower())

    def test_open_application_nonexistent_fails_truthfully(self):
        # Must report failure, never falsely claim success
        result = self.agent.open_application("non_existent_app_xyz_12345")
        self.assertIn("Failed to open", result)
        self.assertNotIn("Successfully", result)

    def test_open_application_url(self):
        with patch("webbrowser.open") as mock_open:
            result = self.agent.open_application("https://example.com")
            mock_open.assert_called_once_with("https://example.com")
            self.assertIn("Successfully opened https://example.com", result)

    def test_open_application_linux_shutil_launch(self):
        with patch("core.gemini_live.IS_WINDOWS", False):
            with patch("shutil.which", return_value="/usr/bin/gnome-calculator"):
                mock_proc = MagicMock()
                mock_proc.poll.return_value = None
                mock_proc.returncode = 0
                with patch("subprocess.Popen", return_value=mock_proc):
                    result = self.agent.open_application("calculator")
                    self.assertIn("Successfully launched", result)

    def test_switch_window_not_found(self):
        with patch("core.gemini_live.IS_WINDOWS", False):
            with patch("subprocess.run") as mock_run:
                # Return code 1 (not found) for xdotool searches
                mock_res = MagicMock()
                mock_res.returncode = 1
                mock_res.stdout = ""
                mock_run.return_value = mock_res
                with patch.object(self.agent, "open_application", return_value="Failed to open 'fake_window': application not found on this system."):
                    result = self.agent.switch_window("fake_window")
                    self.assertIn("is not open and could not be launched", result)

    def test_minimize_window_not_found_truthfully(self):
        with patch("core.gemini_live.IS_WINDOWS", False):
            with patch("subprocess.run") as mock_run:
                mock_res = MagicMock()
                mock_res.returncode = 1
                mock_run.return_value = mock_res
                result = self.agent.minimize_window("ghost_window")
                self.assertIn("Could not find an open window", result)
                self.assertNotIn("dispatched", result)

    def test_close_application_none_found(self):
        result = self.agent.close_application("completely_fake_process_abc")
        self.assertIn("No running application found", result)
        self.assertNotIn("Successfully closed", result)

    def test_type_keyboard_terminal_uses_shift_v_on_linux(self):
        with patch("core.gemini_live.IS_WINDOWS", False):
            with patch.object(self.agent, "get_active_window", return_value="Active Window: 'Terminal' (Process: gnome-terminal, PID: 123)"):
                with patch("pyperclip.copy") as mock_copy:
                    with patch("pyautogui.hotkey") as mock_hotkey:
                        result = self.agent.type_keyboard("echo test")
                        mock_copy.assert_called_once_with("echo test")
                        mock_hotkey.assert_called_once_with("ctrl", "shift", "v")
                        self.assertIn("Successfully typed 9 characters", result)

    def test_type_keyboard_gui_uses_ctrl_v(self):
        with patch("core.gemini_live.IS_WINDOWS", False):
            with patch.object(self.agent, "get_active_window", return_value="Active Window: 'Firefox' (Process: firefox, PID: 456)"):
                with patch("pyperclip.copy") as mock_copy:
                    with patch("pyautogui.hotkey") as mock_hotkey:
                        result = self.agent.type_keyboard("https://google.com")
                        mock_copy.assert_called_once_with("https://google.com")
                        mock_hotkey.assert_called_once_with("ctrl", "v")
                        self.assertIn("Successfully typed", result)

    def test_press_hotkey_linux_fallback(self):
        with patch("core.gemini_live.IS_WINDOWS", False):
            with patch("pyautogui.hotkey", side_effect=Exception("X11 error")):
                with patch("shutil.which", return_value="/usr/bin/xdotool"):
                    with patch("subprocess.run") as mock_run:
                        result = self.agent.press_hotkey("ctrl+alt+t")
                        self.assertIn("via xdotool", result)
                        mock_run.assert_called_once_with(["xdotool", "key", "ctrl+alt+t"], timeout=2)


if __name__ == "__main__":
    unittest.main()
