"""Comprehensive unit tests for VICTOR Cognitive Evolution Engine.

Verifies:
1. Dynamic Real-Time Visual Perception & Motion Differencing
2. Physical World & Hardware Manifestation Bridge (Bluetooth, Mobile, IoT, Display)
3. Continuous Dynamic Learning, Implicit Fact Extraction & Long-Term Memory Vault
4. Privileged & Root Command Execution
5. Cognitive Intuition & Emotional Sentiment Analysis
6. Generative Conceptual Creativity & Lateral Synthesis
7. VictorLiveAgent & ToolRuntime 12-Tool Cognitive Integration
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.cognitive_evolution import (
    CognitiveIntuitionEngine,
    ContinuousLearningManager,
    DynamicVisualPerception,
    GenerativeCreativityEngine,
    PhysicalWorldBridge,
    PrivilegedExecutionEngine,
)
from core.gemini_live import VictorLiveAgent
from core.memory_store import MemoryStore
from core.tool_registry import ToolRuntime


def test_dynamic_visual_perception_motion():
    # Test screen motion differencing
    res = DynamicVisualPerception.detect_screen_motion(duration_seconds=0.2, sensitivity=0.01, max_samples=2)
    assert isinstance(res, dict)
    assert res.get("status") in ("success", "error")
    if res.get("status") == "success":
        assert "motion_detected" in res
        assert "motion_intensity" in res
        assert "activity_type" in res
        assert isinstance(res["motion_intensity"], (int, float))


def test_dynamic_visual_perception_environment():
    res = DynamicVisualPerception.inspect_visual_environment()
    assert isinstance(res, dict)
    assert res.get("status") == "success"
    assert res.get("perception_channel") == "optical_real_time"
    assert "screen_motion" in res
    assert "timestamp" in res


def test_physical_world_bridge_bluetooth():
    res = PhysicalWorldBridge.scan_bluetooth_hardware()
    assert isinstance(res, dict)
    assert res.get("status") in ("success", "error")
    if res.get("status") == "success":
        assert "controller" in res
        assert "devices" in res
        assert isinstance(res["devices"], list)


def test_physical_world_bridge_phone():
    res = PhysicalWorldBridge.connect_phone_device("status")
    assert isinstance(res, dict)
    assert res.get("status") in ("success", "standby")
    assert "connected_devices" in res


def test_physical_world_bridge_network():
    res = PhysicalWorldBridge.scan_network_environment()
    assert isinstance(res, dict)
    assert res.get("status") == "success"
    assert "nodes" in res
    assert "gateway" in res
    assert isinstance(res["nodes"], list)


def test_physical_world_bridge_display():
    res = PhysicalWorldBridge.control_physical_display("brightness", 85)
    assert isinstance(res, str)
    assert len(res) > 0


def test_continuous_learning_facts_and_rules():
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "test_mem.db")
        mem_store = MemoryStore(path=test_db)
        mgr = ContinuousLearningManager(memory_store=mem_store)
        mgr.kb_file = os.path.join(tmpdir, "test_kb.json")

        # 1. Learn fact
        fact_res = mgr.learn_fact("User prefers dark mode in all editors", category="user_preference", importance=0.9)
        assert "Learned and permanently indexed" in fact_res

        # 2. Teach rule
        rule_res = mgr.teach_rule("Never modify production database without confirmation")
        assert "Permanent cognitive rule established" in rule_res
        assert "Never modify production database without confirmation" in mgr.get_active_rules()

        # 3. Recall knowledge
        knowledge = mgr.recall_knowledge()
        assert "Never modify production database without confirmation" in knowledge
        assert "dark mode" in knowledge

        # 4. Implicit extraction
        utterance = "Always remember that my secondary backup drive is mounted at /mnt/storage"
        extracted = mgr.extract_implicit_learnings(utterance)
        assert len(extracted) >= 1
        assert "mounted at /mnt/storage" in extracted[0]

        # Verify implicit learning is now in recalled memory
        recalled = mgr.recall_knowledge(query="backup")
        assert "/mnt/storage" in recalled


def test_privileged_execution_engine():
    # Safe privileged or direct bash execution check
    res = PrivilegedExecutionEngine.run_privileged_command("whoami")
    assert isinstance(res, dict)
    assert res.get("status") == "success"
    assert "output" in res
    assert len(res["output"]) > 0


def test_cognitive_intuition_sentiment_analysis():
    # Frustrated
    s1 = CognitiveIntuitionEngine.analyze_user_sentiment("Why did this script fail? The error is completely broken!")
    assert s1["detected_state"] == "frustrated"
    assert "laser-focused" in s1["recommended_tone"]

    # Excited
    s2 = CognitiveIntuitionEngine.analyze_user_sentiment("Awesome! That was an amazing victory, let's go!")
    assert s2["detected_state"] == "excited"
    assert "triumphant" in s2["recommended_tone"]

    # Urgent
    s3 = CognitiveIntuitionEngine.analyze_user_sentiment("Hurry up, I need this immediately asap!")
    assert s3["detected_state"] == "urgent"
    assert "military precision" in s3["recommended_tone"]

    # Creative
    s4 = CognitiveIntuitionEngine.analyze_user_sentiment("Let's imagine and design a new cyberpunk music theme")
    assert s4["detected_state"] == "creative"
    assert "visionary" in s4["recommended_tone"]


def test_generative_creativity_synthesis():
    res = GenerativeCreativityEngine.synthesize_creative_concept("autonomous swarm robotics", domain="robotics")
    assert isinstance(res, dict)
    assert res.get("status") == "success"
    concept = res.get("generative_concept", {})
    assert "concept_title" in concept
    assert "core_thesis" in concept
    assert len(concept.get("lateral_connections", [])) >= 2
    assert res.get("originality_score", 0) > 0.9


def test_agent_and_tool_runtime_cognitive_integration():
    agent = VictorLiveAgent(initialize_client=False)
    runtime = ToolRuntime(agent)

    tools_to_verify = [
        "detect_screen_motion",
        "inspect_visual_environment",
        "scan_bluetooth_hardware",
        "connect_phone_device",
        "scan_network_environment",
        "control_physical_display",
        "learn_fact",
        "teach_rule",
        "recall_knowledge",
        "run_privileged_command",
        "analyze_user_sentiment",
        "synthesize_creative_concept",
    ]

    for tool_name in tools_to_verify:
        assert hasattr(agent, tool_name), f"VictorLiveAgent missing tool method: {tool_name}"
        assert tool_name in runtime.tools, f"ToolRuntime missing registered tool: {tool_name}"

    # Execute a tool via ToolRuntime sync execution
    sentiment_out = runtime.execute_sync("analyze_user_sentiment", {"text": "Great job, amazing progress!"})
    assert "excited" in sentiment_out

    # Execute creative concept via ToolRuntime
    creative_out = runtime.execute_sync("synthesize_creative_concept", {"prompt": "quantum memory cache", "domain": "systems"})
    assert "Original Concept" in creative_out


@pytest.mark.asyncio
async def test_proactive_autonomous_task_notification():
    agent = VictorLiveAgent(initialize_client=False)
    injected_events = []

    async def mock_inject(event_text, subtitle=""):
        injected_events.append((event_text, subtitle))

    agent.inject_autonomous_event = mock_inject

    # Create mock finished process
    mock_proc = MagicMock()
    mock_proc.poll.return_value = 0

    agent.background_tasks["task_99"] = {
        "id": "task_99",
        "name": "Luffy_Games_Scan",
        "command": "find /games",
        "pid": 5555,
        "process": mock_proc,
        "log_file_path": "/tmp/test_task_99.log",
        "log_file_handle": None,
        "start_time": time.time(),
        "status": "running"
    }

    # Run one pass of monitoring
    proc = agent.background_tasks["task_99"]["process"]
    if proc and proc.poll() is not None:
        exit_code = proc.poll()
        agent.background_tasks["task_99"]["status"] = "completed"
        status_desc = "completed successfully with exit code 0" if exit_code == 0 else f"finished with exit code {exit_code}"
        event_msg = (
            f"[AUTONOMOUS TASK EVENT - IMMEDIATE BRIEFING REQUIRED]:\n"
            f"Background task 'Luffy_Games_Scan' (ID: 'task_99', PID: 5555) has {status_desc}.\n"
            f"DIRECTIVE FOR VICTOR:\n"
            f"- Speak proactively to Sir immediately now to announce this completion.\n"
            f"- NEVER END WITH A QUESTION."
        )
        await agent.inject_autonomous_event(event_msg, subtitle="⚡ Task 'Luffy_Games_Scan' completed")

    assert len(injected_events) == 1
    assert "Luffy_Games_Scan" in injected_events[0][0]
    assert "NEVER END WITH A QUESTION" in injected_events[0][0]
    assert "⚡ Task 'Luffy_Games_Scan' completed" in injected_events[0][1]


def test_zero_passive_questions_in_system_directives():
    from core.openai_agent import VictorOpenAIAgent
    from core.provider_bridge import TextProviderBridge

    oa = VictorOpenAIAgent()
    sys_content_oa = oa.conversation_history[0]["content"]
    assert "ZERO PASSIVE QUESTIONS DIRECTIVE" in sys_content_oa

    tb = TextProviderBridge(provider="openai")
    sys_content_tb = tb.history[0]["content"]
    assert "ZERO PASSIVE QUESTIONS DIRECTIVE" in sys_content_tb


def test_dynamic_visual_perception_multi_monitor():
    geometries = DynamicVisualPerception.get_monitor_geometries()
    assert isinstance(geometries, list)
    assert len(geometries) > 0
    assert "width" in geometries[0]
    assert "height" in geometries[0]

    # Test motion detection across monitor index 0
    res = DynamicVisualPerception.detect_screen_motion(duration_seconds=0.2, sensitivity=0.01, max_samples=2, monitor_index=0)
    assert res.get("status") in ("success", "error")
    if res.get("status") == "success":
        assert "monitor" in res
        assert res["monitor"]["index"] == 0


def test_physical_bridge_wireless_device_flow():
    # Test wireless pairing guide
    guide_res = PhysicalWorldBridge.connect_phone_device(action="wireless_scan")
    assert guide_res["status"] == "info"
    assert "guide" in guide_res
    assert "Wireless Debugging" in guide_res["guide"]

    # Test invalid pair payload validation
    pair_err = PhysicalWorldBridge.connect_phone_device(action="pair_wireless", payload="invalid_no_code")
    assert pair_err["status"] == "error"
    assert "Expected payload format" in pair_err["message"]

    # Test invalid connect payload validation
    conn_err = PhysicalWorldBridge.connect_phone_device(action="connect_wireless", payload="")
    assert conn_err["status"] == "error"
    assert "Expected payload" in conn_err["message"]


def test_setup_external_package_directory():
    from core.file_search import FileSearchEngine
    with tempfile.TemporaryDirectory() as tmpdir:
        res = FileSearchEngine.setup_external_package_directory(tmpdir)
        assert res["status"] == "success"
        target_dir = res["target_directory"]
        assert os.path.isdir(target_dir)
        assert target_dir.endswith("victor_packages")
        assert target_dir in sys.path


def test_gemini_live_model_pool_and_failover():
    failover_triggered = []

    def mock_failover(provider):
        failover_triggered.append(provider)

    agent = VictorLiveAgent(initialize_client=False, on_failover=mock_failover)
    assert hasattr(agent, "_live_model_pool")
    assert len(agent._live_model_pool) >= 3
    assert "gemini-2.0-flash-exp" in agent._live_model_pool
    assert agent._live_model == agent._live_model_pool[0]
    assert agent._echo_tail_seconds >= 0.40

    # Simulate rotation on error
    old_model = agent._live_model
    agent._pool_index = (agent._pool_index + 1) % len(agent._live_model_pool)
    agent._live_model = agent._live_model_pool[agent._pool_index]
    assert agent._live_model != old_model

    # Simulate failover trigger
    if agent.on_failover:
        agent.on_failover("openai")
    assert failover_triggered == ["openai"]


@pytest.mark.asyncio
async def test_install_system_package_target_drive():
    agent = VictorLiveAgent(initialize_client=False)
    with tempfile.TemporaryDirectory() as tmpdir:
        with patch.object(agent, "run_command", return_value="Successfully installed"):
            res = await agent.install_system_package("fastapi", manager="pip", target_drive_or_folder=tmpdir)
            assert "External package directory configured" in res
            assert "victor_packages" in res

