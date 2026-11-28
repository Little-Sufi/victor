import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from core.mobile_pc_link import VictorMobilePcLinkServer
from core.pc_control import control_pc_action, get_full_pc_telemetry, run_pc_shell


class MobilePcLinkAndControlTests(unittest.TestCase):
    def test_pc_control_real_telemetry_and_shell(self):
        tel = get_full_pc_telemetry()
        self.assertIn("os", tel)
        self.assertIn("hostname", tel)
        res = run_pc_shell("echo victor_ok")
        self.assertTrue(res["ok"])
        self.assertIn("victor_ok", res["stdout"])

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "note.txt"
            wr = control_pc_action("write_file", {"path": str(p), "content": "hello_victor"})
            self.assertTrue(wr["ok"])
            rd = control_pc_action("read_file", {"path": str(p)})
            self.assertTrue(rd["ok"])
            self.assertEqual(rd["content"], "hello_victor")

    def test_pairing_and_bidirectional_relay(self):
        with tempfile.TemporaryDirectory() as tmp:
            srv = VictorMobilePcLinkServer(
                host="127.0.0.1",
                port=18775,
                state_dir=Path(tmp),
                ai_handler=lambda prompt: f"Verified AI reply for: {prompt}",
            )
            srv.start()
            try:
                base = "http://127.0.0.1:18775"
                code = srv.state.pairing_code

                # 1. Invalid code must be rejected with 403
                bad_req = urllib.request.Request(
                    f"{base}/api/pair",
                    data=json.dumps({"code": "000000", "device_name": "TestPhone"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=5)
                self.assertEqual(ctx.exception.code, 403)

                # 2. Valid security code issues session token
                good_req = urllib.request.Request(
                    f"{base}/api/pair",
                    data=json.dumps({"code": code, "device_name": "Pixel 9"}).encode(),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(good_req, timeout=5) as resp:
                    pair_data = json.loads(resp.read().decode())
                self.assertTrue(pair_data["paired"])
                tok = pair_data["session_token"]

                # 3. Mobile -> PC AI chat & shell execution
                chat_req = urllib.request.Request(
                    f"{base}/api/chat",
                    data=json.dumps({"prompt": "check battery"}).encode(),
                    headers={"Content-Type": "application/json", "X-Victor-Token": tok},
                    method="POST",
                )
                with urllib.request.urlopen(chat_req, timeout=5) as resp:
                    chat_data = json.loads(resp.read().decode())
                self.assertIn("Verified AI reply", chat_data["reply"])

                exec_req = urllib.request.Request(
                    f"{base}/api/pc/exec",
                    data=json.dumps({"action": "shell", "params": {"command": "echo pc_linked"}}).encode(),
                    headers={"Content-Type": "application/json", "X-Victor-Token": tok},
                    method="POST",
                )
                with urllib.request.urlopen(exec_req, timeout=5) as resp:
                    exec_data = json.loads(resp.read().decode())
                self.assertIn("pc_linked", exec_data["stdout"])

                # 4. PC -> Mobile dispatch & Mobile telemetry poll
                disp_req = urllib.request.Request(
                    f"{base}/api/mobile/dispatch",
                    data=json.dumps({"action": "speak", "payload": {"text": "Link established"}}).encode(),
                    headers={"Content-Type": "application/json", "X-Victor-Token": tok},
                    method="POST",
                )
                with urllib.request.urlopen(disp_req, timeout=5) as resp:
                    self.assertTrue(json.loads(resp.read().decode())["queued"])

                sync_req = urllib.request.Request(
                    f"{base}/api/sync/telemetry",
                    data=json.dumps({"telemetry": {"battery_percent": 88}}).encode(),
                    headers={"Content-Type": "application/json", "X-Victor-Token": tok},
                    method="POST",
                )
                with urllib.request.urlopen(sync_req, timeout=5) as resp:
                    sync_data = json.loads(resp.read().decode())
                self.assertEqual(len(sync_data["pending_mobile_tasks"]), 1)
                self.assertEqual(sync_data["pending_mobile_tasks"][0]["action"], "speak")

                # 5. Transfer drop & inbox read
                tx_req = urllib.request.Request(
                    f"{base}/api/transfer/send",
                    data=json.dumps({"sender": "Pixel 9", "title": "Note", "content": "target=10.0.0.1"}).encode(),
                    headers={"Content-Type": "application/json", "X-Victor-Token": tok},
                    method="POST",
                )
                with urllib.request.urlopen(tx_req, timeout=5) as resp:
                    self.assertTrue(json.loads(resp.read().decode())["ok"])

                inbox_req = urllib.request.Request(
                    f"{base}/api/transfer/inbox",
                    headers={"X-Victor-Token": tok},
                )
                with urllib.request.urlopen(inbox_req, timeout=5) as resp:
                    inbox = json.loads(resp.read().decode())
                self.assertEqual(inbox["transfers"][-1]["content"], "target=10.0.0.1")
            finally:
                srv.stop()


if __name__ == "__main__":
    unittest.main()
