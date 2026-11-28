import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.gateways.aster_bridge import AsterPhoneBridge


class TestAsterPhoneBridge(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.bridge = AsterPhoneBridge()
        self.bridge.config_dir = Path(self.temp_dir)
        self.bridge.settings_file = self.bridge.config_dir / "aster_settings.json"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_settings_persistence(self):
        self.bridge.save_settings("http://192.168.31.55:8080")
        self.assertEqual(self.bridge.phone_url, "http://192.168.31.55:8080")
        self.assertTrue(self.bridge.settings_file.is_file())

        # Reload
        bridge2 = AsterPhoneBridge()
        bridge2.config_dir = Path(self.temp_dir)
        bridge2.settings_file = bridge2.config_dir / "aster_settings.json"
        bridge2._load_settings()
        self.assertEqual(bridge2.phone_url, "http://192.168.31.55:8080")

    def test_phone_status_fallback(self):
        status = self.bridge.get_phone_status()
        self.assertIn("status", status)
        self.assertIn("data", status)
        self.assertIn("battery_level", status["data"])

    def test_fetch_notifications(self):
        notifs = self.bridge.fetch_notifications(limit=5)
        self.assertEqual(notifs["status"], "success")
        self.assertIn("notifications", notifs)

    def test_send_and_read_sms(self):
        # 1. Send SMS
        sms_res = self.bridge.send_sms("+1234567890", "System audit nominal, Sir.")
        self.assertIn(sms_res["status"], ("success", "staged"))

        # 2. Read SMS
        inbox_res = self.bridge.read_recent_sms(limit=5)
        self.assertEqual(inbox_res["status"], "success")
        self.assertIn("messages", inbox_res)

    def test_incoming_event_handling(self):
        callback_mock = MagicMock()
        self.bridge.register_event_callback(callback_mock)

        event = {
            "type": "sms_received",
            "sender": "+1987654321",
            "content": "Meeting moved to 3 PM",
        }
        res = self.bridge.handle_incoming_event(event)
        self.assertEqual(res["status"], "accepted")
        callback_mock.assert_called_once_with(event)

    def test_live_agent_aster_tools(self):
        from core.gemini_live import VictorLiveAgent
        agent = VictorLiveAgent(initialize_client=False)
        agent.aster_bridge = self.bridge

        st = agent.aster_phone_status()
        self.assertIn("status", st)

        nt = agent.aster_fetch_notifications(limit=3)
        self.assertEqual(nt["status"], "success")

        sms = agent.aster_send_sms("+1000", "Live agent test")
        self.assertIn(sms["status"], ("success", "staged"))
