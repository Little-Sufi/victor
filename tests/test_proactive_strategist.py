import os
import shutil
import tempfile
import unittest
from pathlib import Path
from core.proactive_strategist import ProactiveStrategist


class TestProactiveStrategist(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.strategist = ProactiveStrategist()
        # Override config dir to use isolated temporary vault
        self.strategist.config_dir = Path(self.temp_dir)
        self.strategist.ledger_file = self.strategist.config_dir / "active_strategies.json"

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_propose_advancement_strategy_default(self):
        res = self.strategist.propose_advancement_strategy()
        self.assertEqual(res["status"], "success")
        strat = res["strategy"]
        self.assertIn("autonomous_system_dominion", strat["domain"])
        self.assertIn("thesis", strat)
        self.assertIn("ideological_model", strat)
        self.assertTrue(len(strat["advancement_vectors"]) >= 3)
        self.assertTrue(len(strat["recommended_tool_chain"]) >= 1)
        self.assertTrue(self.strategist.ledger_file.is_file())

    def test_propose_advancement_strategy_domains(self):
        domains = [
            "revenue_compounding",
            "offensive_security_posture",
            "workspace_cross_synthesis",
            "cognitive_architecture_evolution",
        ]
        for dom in domains:
            res = self.strategist.propose_advancement_strategy(domain=dom)
            self.assertEqual(res["status"], "success")
            self.assertEqual(res["strategy"]["domain"], dom)

    def test_synthesize_novel_workflow(self):
        res = self.strategist.synthesize_novel_workflow("Cross-Cloud Pipeline Orchestration")
        self.assertEqual(res["status"], "success")
        wf = res["workflow"]
        self.assertEqual(wf["objective"], "Cross-Cloud Pipeline Orchestration")
        self.assertTrue(len(wf["execution_phases"]) >= 4)
        first_phase = wf["execution_phases"][0]
        self.assertIn("phase", first_phase)
        self.assertIn("tools", first_phase)
        self.assertIn("purpose", first_phase)

    def test_list_active_strategies(self):
        self.strategist.propose_advancement_strategy("revenue_compounding")
        self.strategist.propose_advancement_strategy("offensive_security_posture")
        listed = self.strategist.list_active_strategies()
        self.assertEqual(listed["status"], "success")
        self.assertTrue(listed["total_strategies"] >= 2)
        self.assertEqual(len(listed["strategies"]), 2)

    def test_continuous_background_analysis_throttling(self):
        # 1. Reset synthesis time to 0 -> should synthesize
        self.strategist._last_synthesis_time = 0.0
        first_run = self.strategist.run_continuous_background_analysis()
        self.assertIsNotNone(first_run)
        self.assertEqual(first_run["status"], "success")

        # 2. Immediate second call -> should throttle (return None)
        second_run = self.strategist.run_continuous_background_analysis()
        self.assertIsNone(second_run)

    def test_autonomous_sentinel_proactive_dispatch(self):
        from core.autonomous_sentinel import AutonomousSentinel
        from unittest.mock import MagicMock
        mock_agent = MagicMock()
        sentinel = AutonomousSentinel(agent=mock_agent)
        sentinel.strategist = self.strategist
        self.strategist._last_synthesis_time = 0.0
        sentinel._run_proactive_strategy_analysis()
        # Verify strategy was synthesized in vault
        vault_res = self.strategist.list_active_strategies()
        self.assertTrue(vault_res["total_strategies"] >= 1)

    def test_live_agent_strategist_tools(self):
        from core.gemini_live import VictorLiveAgent
        agent = VictorLiveAgent(initialize_client=False)
        agent.strategist = self.strategist

        # Test propose_advancement_strategy tool
        strat_res = agent.propose_advancement_strategy(domain="revenue_compounding")
        self.assertEqual(strat_res["status"], "success")
        self.assertEqual(strat_res["strategy"]["domain"], "revenue_compounding")

        # Test synthesize_novel_workflow tool
        wf_res = agent.synthesize_novel_workflow(objective="Deploy High-Yield Bot")
        self.assertEqual(wf_res["status"], "success")
        self.assertEqual(wf_res["workflow"]["objective"], "Deploy High-Yield Bot")

        # Test list_active_strategies tool
        list_res = agent.list_active_strategies()
        self.assertEqual(list_res["status"], "success")
        self.assertTrue(list_res["total_strategies"] >= 1)
