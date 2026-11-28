"""Unit tests for Live Email, WhatsApp, Instagram, and Autonomous Sentinel."""

import unittest
from unittest.mock import MagicMock, patch

from core.autonomous_sentinel import AutonomousSentinel
from core.connectors.live_email_engine import LiveEmailEngine
from core.connectors.live_instagram_engine import LiveInstagramEngine
from core.connectors.live_whatsapp_engine import LiveWhatsAppEngine


class TestLiveCommunicationEngines(unittest.TestCase):

    def test_email_engine_unconfigured_status(self):
        engine = LiveEmailEngine(email_address="", app_password="")
        status = engine.status()
        self.assertEqual(status["status"], "unconfigured")
        self.assertFalse(status["configured"])
        self.assertGreater(len(status["requirements"]), 0)

        # Unconfigured read returns explicit unconfigured notice, not hallucinations
        res = engine.fetch_unread_emails()
        self.assertEqual(res["status"], "unconfigured")
        self.assertEqual(len(res["emails"]), 0)

    def test_whatsapp_engine_unconfigured_status(self):
        engine = LiveWhatsAppEngine(phone_number_id="", access_token="")
        status = engine.status()
        self.assertEqual(status["status"], "unconfigured")
        self.assertFalse(status["configured"])
        self.assertGreater(len(status["requirements"]), 0)

        # Unconfigured send returns explicit unconfigured notice
        res = engine.send_message(recipient="+1234567890", message="Test")
        self.assertEqual(res["status"], "unconfigured")

    def test_instagram_engine_unconfigured_status(self):
        engine = LiveInstagramEngine(account_id="", access_token="")
        status = engine.status()
        self.assertEqual(status["status"], "unconfigured")
        self.assertFalse(status["configured"])
        self.assertGreater(len(status["requirements"]), 0)

        res = engine.get_conversations()
        self.assertEqual(res["status"], "unconfigured")
        self.assertEqual(len(res["threads"]), 0)

    def test_sentinel_initialization_and_lifecycle(self):
        mock_agent = MagicMock()
        mock_email = MagicMock()
        mock_email.is_configured.return_value = False
        mock_telegram = MagicMock()
        mock_telegram.token = ""

        sentinel = AutonomousSentinel(
            agent=mock_agent,
            email_engine=mock_email,
            telegram_gateway=mock_telegram,
        )
        self.assertFalse(sentinel.is_running)

        sentinel.start()
        self.assertTrue(sentinel.is_running)
        self.assertIsNotNone(sentinel._sentinel_thread)

        sentinel.stop()
        self.assertFalse(sentinel.is_running)


if __name__ == "__main__":
    unittest.main()
