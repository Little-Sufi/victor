"""Unit tests for VICTOR Autonomous Adaptation Engine.

Verifies:
1. Dynamic host environment introspection without hardcoded assumptions.
2. Cross-session persistent association learning for apps and drive mounts.
3. Dynamic on-the-fly Python tool synthesis, compilation, and hot-reloading into ToolRuntime.
4. Reflexive fault diagnosis and self-healing.
"""

import json
import os
import shutil
import tempfile
import pytest

from core.adaptive_engine import AdaptiveEngine
from core.gemini_live import VictorLiveAgent
from core.tool_registry import ToolRuntime


def test_environment_introspection():
    profile = AdaptiveEngine.introspect_environment()
    assert isinstance(profile, dict)
    assert "os_family" in profile
    assert profile["os_family"] in ("linux", "windows", "macos", "other")
    assert "package_managers" in profile
    assert isinstance(profile["package_managers"], list)
    assert "mounts" in profile
    assert isinstance(profile["mounts"], list)
    assert "screens" in profile
    assert isinstance(profile["screens"], list)


def test_learn_and_recall_associations():
    with tempfile.TemporaryDirectory() as tmpdir:
        test_file = os.path.join(tmpdir, "adaptive_profile.json")
        orig_file = AdaptiveEngine.PROFILE_FILE
        AdaptiveEngine.PROFILE_FILE = test_file
        try:
            res = AdaptiveEngine.learn_association("mounts", "steam_games", "/run/media/user/SSD")
            assert res["status"] == "success"
            assert AdaptiveEngine.get_association("mounts", "steam_games") == "/run/media/user/SSD"

            # Learn custom app
            AdaptiveEngine.learn_association("applications", "cyber_browser", "/opt/brave/brave")
            assert AdaptiveEngine.get_association("applications", "cyber_browser") == "/opt/brave/brave"
        finally:
            AdaptiveEngine.PROFILE_FILE = orig_file


def test_synthesize_custom_tool_and_hot_reload():
    agent = VictorLiveAgent(initialize_client=False)
    runtime = ToolRuntime(agent)

    with tempfile.TemporaryDirectory() as tmpdir:
        orig_tools_dir = AdaptiveEngine.TOOLS_DIR
        AdaptiveEngine.TOOLS_DIR = tmpdir
        try:
            code = (
                "def calculate_orbital_period(semi_major_axis_au: float) -> str:\n"
                "    \"\"\"Calculates planetary orbital period in Earth years using Kepler's 3rd Law.\"\"\"\n"
                "    import math\n"
                "    years = round(math.sqrt(float(semi_major_axis_au) ** 3), 2)\n"
                "    return f'Orbital Period for {semi_major_axis_au} AU: {years} Earth years.'\n"
            )

            res = AdaptiveEngine.synthesize_custom_tool(
                tool_name="calculate_orbital_period",
                python_code=code,
                description="Keplerian orbital period calculator",
                runtime=runtime,
                agent=agent,
            )

            assert res["status"] == "success"
            assert "calculate_orbital_period" in runtime.tools
            assert hasattr(agent, "calculate_orbital_period")

            # Execute the synthesized tool via ToolRuntime!
            result_str = runtime.execute_sync("calculate_orbital_period", {"semi_major_axis_au": 5.2})
            assert "Orbital Period for 5.2 AU" in result_str
            assert "11.86 Earth years" in result_str

            # Verify it's in list_synthesized_tools
            tools_list = AdaptiveEngine.list_synthesized_tools()
            assert any(t["name"] == "calculate_orbital_period" for t in tools_list)
        finally:
            AdaptiveEngine.TOOLS_DIR = orig_tools_dir


def test_auto_diagnose_and_heal():
    res = AdaptiveEngine.auto_diagnose_and_heal("Microphone feedback and acoustic echo detected")
    assert res["status"] == "success"
    assert any("Adapted acoustic echo gate" in a for a in res["actions_taken"])

    res2 = AdaptiveEngine.auto_diagnose_and_heal("Application not found on desktop")
    assert res2["status"] == "success"
    assert any("Scanned application catalog" in a for a in res2["actions_taken"])


def test_environment_prompt_summary():
    summary = AdaptiveEngine.get_environment_prompt_summary()
    assert isinstance(summary, str)
    assert "AUTONOMOUS RUNTIME HOST ADAPTATION PROFILE" in summary
    assert "OS & Desktop" in summary
    assert "Audio Architecture" in summary
    assert "Package Managers" in summary
