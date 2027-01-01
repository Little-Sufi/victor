import json
import asyncio
import tempfile
import unittest
from pathlib import Path

import numpy as np

from core.audit import AuditLogger
from core.market_data import MarketData, MarketDataError
from core.memory_store import MemoryStore
from core.permissions import PermissionManager
from core.public_research import validate_public_research_query
from core.scheduler import ScheduledTaskManager
from core.safety import validate_action, validate_command, validate_process_target
from core.gemini_live import VictorLiveAgent
from core.tool_registry import ToolRuntime


class FakeAgent:
    def get_current_time(self, timezone_or_location="local"):
        return f"time:{timezone_or_location}"

    def get_system_status(self):
        return "nominal"


class RuntimeServicesTests(unittest.TestCase):
    def test_permission_ask_then_session_grant(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audit = AuditLogger(str(root / "audit.jsonl"))
            manager = PermissionManager(str(root / "permissions.json"), audit=audit)
            manager.set_policy("shell_command", "ask")
            decision = manager.check("shell_command", {"command": "echo test"})
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.status, "approval_required")
            self.assertIsNotNone(decision.request_id)
            manager.grant("shell_command")
            granted = manager.check("shell_command", {"command": "echo test"})
            self.assertTrue(granted.allowed)
            self.assertEqual(granted.status, "allowed")
            # The safety layer still blocks destructive commands even after grant.
            blocked = manager.check("shell_command", {"command": "del C:\\Users\\me\\file.txt"})
            self.assertFalse(blocked.allowed)
            self.assertEqual(blocked.status, "safety_blocked")
            with self.assertRaises(ValueError):
                manager.grant("unknown_action")
            self.assertGreaterEqual(len(audit.tail()), 3)

    def test_protected_filesystem_path_is_blocked_by_safety(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = PermissionManager(str(Path(directory) / "permissions.json"))
            manager.set_policy("filesystem_write", "allow")
            decision = manager.check("filesystem_write", {"path": r"C:\Windows\System32\drivers\etc\hosts"})
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.status, "safety_blocked")

    def test_memory_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = MemoryStore(str(Path(directory) / "memory.db"))
            memory_id = store.remember("The preferred editor is VS Code", category="preference", tags=["editor"])
            matches = store.recall("VS Code")
            self.assertEqual(matches[0]["id"], memory_id)
            self.assertTrue(store.forget(memory_id))
            self.assertEqual(store.recall("VS Code"), [])

    def test_market_symbol_validation_is_local(self):
        with self.assertRaises(MarketDataError):
            MarketData().quote("bad symbol!")

    def test_default_policy_uses_least_privilege(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = PermissionManager(str(Path(directory) / "permissions.json"))
            for action in (
                "shell_command", "filesystem_write", "package_install", "process_control",
                "financial_execution", "comms_send", "code_modification",
            ):
                self.assertEqual(manager.policy(action), "ask", action)
            for action in ("camera_access", "screen_access", "scheduling", "network_access"):
                self.assertEqual(manager.policy(action), "allow", action)
            self.assertEqual(
                manager.check("shell_command", {"command": "echo open"}).status,
                "approval_required",
            )

    def test_safety_blocks_destructive_and_critical_operations(self):
        self.assertFalse(validate_command(r"Remove-Item C:\Windows\System32\kernel32.dll").allowed)
        self.assertFalse(validate_command("shutdown /s /t 0").allowed)
        self.assertFalse(validate_process_target("lsass.exe").allowed)
        self.assertTrue(validate_command("Get-Process").allowed)
        self.assertFalse(validate_action("desktop_control", {"operation": "open_application", "app": "powershell -Command Remove-Item C:\\Windows"}).allowed)

    def test_public_research_query_is_not_content_filtered(self):
        self.assertTrue(validate_public_research_query("public biography of an adult performer").allowed)
        self.assertTrue(validate_public_research_query("find explicit videos on OnlyFans").allowed)
        self.assertFalse(validate_public_research_query("   ").allowed)

    def test_audio_gate_does_not_reopen_on_empty_output_queue(self):
        agent = VictorLiveAgent(initialize_client=False)
        agent.is_running = True
        agent.is_speaking = True
        agent.audio_in_queue = asyncio.Queue()
        agent.audio_out_queue = asyncio.Queue()
        agent.loop = asyncio.new_event_loop()
        try:
            agent._mic_callback(np.zeros(1024, dtype=np.int16).tobytes(), 1024, None, None)
            self.assertTrue(agent.audio_in_queue.empty())
            agent.is_speaking = False
            agent._audio_suppression_until = 0.0
            agent._mic_callback(np.zeros(1024, dtype=np.int16).tobytes(), 1024, None, None)
            self.assertTrue(agent.audio_in_queue.empty())
        finally:
            agent.loop.close()

    def test_scheduler_persists_and_cancels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "scheduled.json")
            scheduler = ScheduledTaskManager(path, executor=lambda name, args: "done")
            task_id = scheduler.add("status", "get_system_status", {}, "2099-01-01T00:00:00+00:00")
            self.assertEqual(scheduler.list()[0]["id"], task_id)
            self.assertTrue(scheduler.cancel(task_id))
            scheduler.stop()

    def test_provider_neutral_tool_schema_and_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = ToolRuntime(
                FakeAgent(),
                memory=MemoryStore(str(root / "memory.db")),
                permissions=PermissionManager(str(root / "permissions.json"), audit=AuditLogger(str(root / "audit.jsonl"))),
                scheduler=ScheduledTaskManager(str(root / "scheduled.json")),
            )
            self.assertTrue(any(tool["function"]["name"] == "get_current_time" for tool in runtime.openai_tools()))
            self.assertEqual(runtime.execute_sync("get_current_time", {"timezone_or_location": "UTC"}), "time:UTC")
            self.assertTrue(json.loads(runtime.execute_sync("permission_status"))["policies"])
            self.assertIn("Explicit user confirmation", runtime.execute_sync("grant_permission", {"action": "shell_command"}))

    def test_host_runtime_exposes_app_catalog_and_victor_window_control(self):
        requested_modes = []
        agent = VictorLiveAgent(on_window_mode_change=requested_modes.append, initialize_client=False)
        runtime = ToolRuntime(agent)
        names = {tool["function"]["name"] for tool in runtime.openai_tools()}
        self.assertTrue({"list_applications", "launch_application", "set_victor_window_mode"}.issubset(names))
        result = runtime.execute_sync("set_victor_window_mode", {"mode": "compact"})
        self.assertIn("compact", result)
        self.assertEqual(requested_modes, ["compact"])


if __name__ == "__main__":
    unittest.main()
