"""Comprehensive unit tests for Victor's Azaris-grade autonomous upgrades:
- MCP Hub and dynamic Gemini tool resolution
- Composio & SaaS Connectors (Stripe, Meta Ads)
- Autonomous Revenue Engine (Shorts, Ad Spend, Overdue Invoices, Freelance Scout)
- Human-in-the-loop Approval Cards & Telegram Remote Gateway
- Boundary-less Dark Cyan UI WebBridge integration
"""

import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.autonomous_engine import AutonomousGoalExecutor
from core.composio_bridge import ComposioBridge
from core.connectors.meta_ads_connector import MetaAdsConnector
from core.connectors.stripe_connector import StripeConnector
from core.gateways.telegram_bot import TelegramGatewayDaemon
from core.gemini_live import VictorLiveAgent
from core.mcp_hub import MCPHub
from core.permissions import ApprovalAction, ApprovalCard, ApprovalRequest, PermissionManager
from core.revenue_engine import RevenueEngine
from core.tool_registry import ToolRuntime
from interface.web_bridge import VictorWebBridge


class TestMCPHub(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.hub = MCPHub()

    def test_servers_loaded_from_config(self):
        self.assertIn("filesystem", self.hub.servers)
        self.assertIn("sqlite", self.hub.servers)
        self.assertIn("github", self.hub.servers)
        self.assertIn("brave-search", self.hub.servers)
        self.assertIn("memory", self.hub.servers)

    def test_tool_handler_resolution(self):
        h1 = self.hub.get_tool_handler("mcp_filesystem_read_file")
        self.assertIsNotNone(h1)
        h2 = self.hub.get_tool_handler("filesystem_read_file")
        self.assertIsNotNone(h2)
        h3 = self.hub.get_tool_handler("mcp_sqlite_query")
        self.assertIsNotNone(h3)

    def test_filesystem_read_and_write(self):
        with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as tf:
            path = tf.name
        try:
            write_res = json.loads(self.hub.mcp_filesystem_write_file(path, "VICTOR MCP AUTONOMOUS DATA"))
            self.assertEqual(write_res.get("status"), "success")
            read_res = json.loads(self.hub.mcp_filesystem_read_file(path))
            self.assertIn("VICTOR MCP AUTONOMOUS DATA", read_res.get("content", ""))
        finally:
            if os.path.exists(path):
                os.remove(path)

    def test_sqlite_query_and_execute(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tf:
            db_path = tf.name
        try:
            create_res = json.loads(self.hub.mcp_sqlite_execute(
                "CREATE TABLE revenue (id INTEGER PRIMARY KEY, client TEXT, amount REAL);",
                db_path=db_path,
            ))
            self.assertEqual(create_res.get("status"), "success")

            insert_res = json.loads(self.hub.mcp_sqlite_execute(
                "INSERT INTO revenue (client, amount) VALUES ('Apex Digital', 4250.0);",
                db_path=db_path,
            ))
            self.assertEqual(insert_res.get("status"), "success")

            query_res = json.loads(self.hub.mcp_sqlite_query("SELECT * FROM revenue;", db_path=db_path))
            self.assertEqual(query_res.get("row_count"), 1)
            self.assertEqual(query_res["rows"][0]["client"], "Apex Digital")
        finally:
            if os.path.exists(db_path):
                os.remove(db_path)

    def test_tool_runtime_registers_mcp(self):
        runtime = ToolRuntime(None)
        mcp_keys = [k for k in runtime.tools.keys() if k.startswith("mcp_")]
        self.assertGreaterEqual(len(mcp_keys), 5)
        self.assertIn("mcp_filesystem_read_file", runtime.tools)


class TestComposioAndConnectors(unittest.TestCase):
    def setUp(self):
        self.bridge = ComposioBridge()

    def test_supported_apps(self):
        apps = self.bridge.list_supported_apps()
        for expected in ["stripe", "meta_ads", "quickbooks", "gmail", "notion", "slack", "hubspot"]:
            self.assertIn(expected, apps)

    def test_stripe_connector_overdue_invoices(self):
        stripe = StripeConnector()
        overdue = stripe.get_overdue_invoices(days_overdue=7)
        self.assertGreaterEqual(len(overdue), 1)
        self.assertTrue(all("amount_formatted" in inv for inv in overdue))

    def test_meta_ads_connector_optimization(self):
        meta = MetaAdsConnector()
        ad_sets = meta.get_ad_sets()
        self.assertGreaterEqual(len(ad_sets), 2)
        loser = [a for a in ad_sets if a["roas"] < 1.8][0]
        res = meta.pause_ad_set(loser["id"])
        self.assertEqual(res["new_state"], "PAUSED")

        winner = [a for a in ad_sets if a["roas"] >= 1.8][0]
        res_budget = meta.update_ad_set_budget(winner["id"], 25000)
        self.assertEqual(res_budget["daily_budget_cents"], 25000)


class TestRevenueEngine(unittest.TestCase):
    def setUp(self):
        self.engine = RevenueEngine()

    def test_optimize_ad_spend_workflow(self):
        result = self.engine.optimize_ad_spend(min_roas=1.8, max_cpa=45.0)
        self.assertEqual(result["status"], "success")
        self.assertGreaterEqual(result["paused_count"], 1)
        self.assertGreaterEqual(result["boosted_count"], 1)
        self.assertGreater(result["projected_monthly_savings_usd"], 0)

    def test_recover_overdue_revenue_workflow(self):
        result = self.engine.recover_overdue_revenue(days_overdue=7)
        self.assertEqual(result["status"], "success")
        self.assertGreater(result["total_overdue_usd"], 0)
        self.assertGreaterEqual(len(result["actions"]), 1)
        # Check that follow-up email drafts exist
        self.assertTrue(all("email_subject" in a and "email_body" in a for a in result["actions"]))

    def test_scout_client_opportunities(self):
        result = self.engine.scout_client_opportunities(min_budget=500.0)
        self.assertEqual(result["status"], "success")
        self.assertGreaterEqual(result["total_found"], 1)
        for opp in result["opportunities"]:
            self.assertGreaterEqual(opp["budget_usd"], 500.0)
            self.assertIn("tailored_proposal", opp)

    def test_viral_short_pipeline(self):
        with tempfile.TemporaryDirectory(prefix="victor_viral_test_") as tmp_dir:
            out_file = os.path.join(tmp_dir, "test_viral_master.mp4")
            result = self.engine.build_viral_short_pipeline(
                source_clips=[],
                output_path=out_file,
                target_resolution=(360, 640),
                fps=15,
                caption_text="VICTOR AI PASSIVE REVENUE TEST",
            )
            self.assertEqual(result["status"], "success")
            self.assertEqual(result["aspect_ratio"], "9:16")
            self.assertTrue(os.path.exists(out_file))
            self.assertGreater(os.path.getsize(out_file), 1000)
            self.assertTrue(result["animated_subtitles"])
            self.assertIn("ambient_soundtrack", result["audio_layers"])


class TestApprovalCardsAndGateways(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp(prefix="victor_perms_test_")
        self.perm_path = os.path.join(self.test_dir, "permissions.json")
        self.pm = PermissionManager(path=self.perm_path)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.test_dir, ignore_errors=True)

    async def test_approval_request_allow_once(self):
        req = self.pm.request_approval(
            action_type="shell_command",
            title="Run deploy script",
            description="Production deployment",
            risk_level="high",
        )
        self.assertEqual(req.card.status, "pending")
        self.assertEqual(len(self.pm.get_pending_approvals()), 1)

        dec = self.pm.resolve_approval(req.card.request_id, ApprovalAction.ALLOW_ONCE)
        self.assertTrue(dec)
        self.assertEqual(req.card.status, "approved_once")
        self.assertEqual(len(self.pm.get_pending_approvals()), 0)

    async def test_approval_request_always_allow_updates_whitelist(self):
        req = self.pm.request_approval(
            action_type="financial_execution",
            title="Auto-reallocate ad budget",
            description="Shift daily budget to winners",
            risk_level="medium",
        )
        dec = self.pm.resolve_approval(req.card.request_id, ApprovalAction.ALWAYS_ALLOW)
        self.assertTrue(dec)
        self.assertEqual(req.card.status, "always_allowed")
        # Check whitelist was updated in permission manager policies
        self.assertEqual(self.pm.policy("financial_execution"), "allow")

    async def test_approval_request_reject(self):
        req = self.pm.request_approval(
            action_type="shell_command",
            title="Dangerous drop table",
            description="SQL DROP TABLE",
            risk_level="critical",
        )
        dec = self.pm.resolve_approval(req.card.request_id, ApprovalAction.REJECT, reason="Security block")
        self.assertFalse(dec)
        self.assertEqual(req.card.status, "rejected")

    async def test_telegram_gateway_callback_flow(self):
        daemon = TelegramGatewayDaemon(permission_manager=self.pm, allowed_chat_ids=[999])
        req = self.pm.request_approval(
            action_type="desktop_control",
            title="Automate browser login",
            description="RPA sequence",
        )
        query = {
            "id": "q1",
            "data": f"apr_once:{req.card.request_id}",
            "message": {"message_id": 101, "chat": {"id": 999}},
        }
        await daemon.handle_callback_query(query)
        self.assertEqual(req.card.status, "approved_once")

    def test_web_bridge_approvals(self):
        events = []
        bridge = VictorWebBridge(
            state_provider=lambda: {},
            on_ready=lambda: None,
            on_send_text=lambda t: None,
            on_toggle_mute=lambda: None,
            on_interrupt=lambda: None,
            on_hide=lambda: None,
            on_window_mode=lambda m: None,
            on_voice_profile=lambda p: None,
            on_quit=lambda: None,
            on_approve_action=lambda req_id, p: events.append(("approve", req_id, p)),
            on_reject_action=lambda req_id, r: events.append(("reject", req_id, r)),
        )
        bridge.approveAction("apr_test_123")
        bridge.approveActionPersistent("apr_test_456", True)
        bridge.rejectAction("apr_test_789")
        bridge.rejectActionWithReason("apr_test_999", "Declined by user")

        self.assertEqual(
            events,
            [
                ("approve", "apr_test_123", False),
                ("approve", "apr_test_456", True),
                ("reject", "apr_test_789", ""),
                ("reject", "apr_test_999", "Declined by user"),
            ],
        )


class TestAutonomousGoalExecutionRouting(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.agent = VictorLiveAgent(initialize_client=False)
        self.executor = AutonomousGoalExecutor(self.agent)

    async def test_revenue_goal_routing_ad_spend(self):
        subtitles = []
        self.agent.on_subtitle_change = lambda msg: subtitles.append(msg)
        report = await self.executor.execute("Please optimize my ad spend and lower CPA")
        self.assertIn("ad spend audit is complete", report.lower())
        self.assertTrue(any("Auditing" in s or "Optimized" in s for s in subtitles))

    async def test_revenue_goal_routing_overdue_invoices(self):
        report = await self.executor.execute("Recover overdue revenue and send invoice reminders")
        self.assertIn("accounts receivable audit complete", report.lower())

    async def test_revenue_goal_routing_client_scout(self):
        report = await self.executor.execute("Scout client opportunities for freelance automation work")
        self.assertIn("freelance opportunities", report.lower())

    async def test_revenue_goal_routing_general_monetization(self):
        report = await self.executor.execute("Help me generate money by automating many tasks with your help")
        self.assertIn("monetization streams", report.lower())
        self.assertIn("ad spend", report.lower())
        self.assertIn("opportunities", report.lower())


class TestAzarisEdgeCasesAndReliability(unittest.IsolatedAsyncioTestCase):
    def test_mcp_hub_includes_mcp_call_tool(self):
        hub = MCPHub()
        tools = hub.get_callable_tools()
        tool_names = [t.__name__ for t in tools]
        self.assertIn("mcp_call_tool", tool_names)

    async def test_approval_request_cross_loop_safety(self):
        card = ApprovalCard("edge_req_1", "cmd", "Title", "Desc")
        req = ApprovalRequest(card)
        # Create future outside of this running loop
        fut = req._ensure_future()

        # Await inside running loop without RuntimeError
        t = asyncio.create_task(req.wait_for_decision(timeout=1.0))
        await asyncio.sleep(0.02)
        req.resolve(ApprovalAction.ALLOW_ONCE)
        decision = await t
        self.assertTrue(decision)

    def test_telegram_sync_request_approval(self):
        pm = PermissionManager()
        daemon = TelegramGatewayDaemon(token="12345:dummy", allowed_chat_ids=[999], permission_manager=pm)
        # Invoking synchronously must not raise RuntimeError: no running event loop
        req = pm.request_approval("shell_command", "Title", "Desc")
        self.assertEqual(req.card.status, "pending")

    def test_meta_ads_live_request_graceful_fallback(self):
        connector = MetaAdsConnector(access_token="invalid_token_test", account_id="act_test_999")
        # Should catch HTTP error gracefully and return valid ad set list
        ad_sets = connector.get_ad_sets()
        self.assertGreaterEqual(len(ad_sets), 2)

    def test_revenue_engine_robust_none_values(self):
        engine = RevenueEngine()
        # Mock connector returning None for ROAS, CPA, and daily budget
        engine.bridge.execute_action = MagicMock(return_value={
            "ad_sets": [{"id": "ad_null", "name": "Null Ad", "roas": None, "cpa": None, "daily_budget_cents": None}]
        })
        res = engine.optimize_ad_spend()
        self.assertEqual(res["status"], "success")

        # Mock overdue invoices returning None for amount_due and days_overdue
        engine.bridge.execute_action = MagicMock(return_value={
            "overdue_invoices": [{"id": None, "amount_due": None, "days_overdue": None, "hosted_invoice_url": None}]
        })
        res_inv = engine.recover_overdue_revenue()
        self.assertEqual(res_inv["status"], "success")

    def test_viral_short_unreadable_clip_fallback(self):
        engine = RevenueEngine()
        with tempfile.TemporaryDirectory() as td:
            out_file = os.path.join(td, "viral_fallback.mp4")
            res = engine.build_viral_short_pipeline(
                source_clips=["/tmp/nonexistent_clip_12345.mp4"],
                output_path=out_file,
                target_resolution=(360, 640),
                fps=10,
            )
            self.assertEqual(res["status"], "success")
            self.assertTrue(os.path.exists(out_file))


if __name__ == "__main__":
    unittest.main()
