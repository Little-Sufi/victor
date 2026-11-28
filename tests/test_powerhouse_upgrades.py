"""Comprehensive tests for Victor Free-Will Autonomy, Precision Input, Security Posture, App Config & Multi-MCP."""

import json
import os
from pathlib import Path

from core.app_config import VictorConfigManager, detect_platform_profile
from core.autonomous_will import AutonomousWillEngine
from core.cognitive_volition import CognitiveVolitionEngine
from core.context_grasp import manage_browser_tab, parse_timestamp_seconds, parse_user_intent
from core.credential_inventory import CredentialInventoryManager
from core.document_publisher import DocumentPublisher
from core.mcp_hub import MCPHub
from core.memory_store import MemoryStore
from core.precision_input import PrecisionInputEngine, compute_bezier_trajectory, scale_coordinates
from core.safety import is_critical_path
from core.security_posture import SecurityPostureEngine


def test_victor_config_manager_and_mcp_routing(tmp_path):
    cfg_path = tmp_path / "victor_settings.json"
    cm = VictorConfigManager(config_path=cfg_path)
    assert cm.get("autonomy.mode") == "free_will"
    assert cm.resolve_mcp_server_for_capability("security_audit") == "security-posture"

    cm.set("mcp_connections.routes.custom_task", "pc-manager", persist=True)
    reloaded = VictorConfigManager(config_path=cfg_path)
    assert reloaded.resolve_mcp_server_for_capability("custom_task") == "pc-manager"
    assert detect_platform_profile() in {"linux", "windows", "android"}


def test_precision_input_scaling_and_bezier():
    x, y = scale_coordinates(0.5, 0.5, coordinate_type="normalized", screen_size=(1920, 1080))
    assert (x, y) == (960, 540)

    x1000, y1000 = scale_coordinates(500, 250, coordinate_type="1000", screen_size=(2000, 1000))
    assert (x1000, y1000) == (1000, 250)

    traj = compute_bezier_trajectory((0, 0), (100, 200), steps=10)
    assert len(traj) == 10
    assert traj[-1] == (100, 200)

    engine = PrecisionInputEngine()
    res = engine.execute_ui_sequence([{"action": "wait", "seconds": 0.01}])
    assert res["status"] == "completed"
    assert res["steps_executed"] == 1


def test_security_posture_integrity_and_secret_scan(tmp_path):
    target_cfg = tmp_path / "sample_cfg.json"
    target_cfg.write_text('{"safe": true}', encoding="utf-8")

    sec = SecurityPostureEngine(project_root=tmp_path)
    base = sec.create_integrity_baseline(paths=[str(target_cfg)])
    assert base["monitored_files"] == 1

    check_ok = sec.verify_file_integrity()
    assert check_ok["status"] == "intact"

    # Mutate file -> verify drift detection
    target_cfg.write_text('{"safe": false}', encoding="utf-8")
    check_drift = sec.verify_file_integrity()
    assert check_drift["status"] == "drift_detected"
    assert len(check_drift["modified"]) == 1

    # Secret scan detects and masks patterns
    leak_file = tmp_path / "leak.py"
    leak_file.write_text('KEY = "AIzaSyDummyKeyValueForTesting123456789012"', encoding="utf-8")
    scan = sec.scan_workspace_secrets(root_path=str(tmp_path))
    assert scan["status"] == "findings_detected"
    assert "****" in scan["findings"][0]["preview"]

    report = sec.generate_posture_report()
    assert "posture_score" in report


def test_linux_critical_path_protection():
    if os.name != "nt":
        assert is_critical_path("/etc/shadow") is True
        assert is_critical_path("/bin/bash") is True
        assert is_critical_path("/home/amkc/victor/main.py") is False


def test_mcphub_dynamic_registration_and_tools(tmp_path):
    mcp_cfg = tmp_path / "mcp_servers.json"
    hub = MCPHub(config_path=str(mcp_cfg))
    assert hub.get_callable_tools()
    names = {fn.__name__ for fn in hub.get_callable_tools()}
    assert {
        "mcp_sec_posture_report",
        "mcp_biz_scout_opportunities",
        "mcp_register_server",
        "mcp_configure_connection",
        "mcp_pc_create_file",
    }.issubset(names)

    reg = json.loads(
        hub.mcp_register_server(
            name="custom-http-mcp",
            transport="sse",
            url="http://127.0.0.1:9000/sse",
            description="Custom Test SSE MCP",
        )
    )
    assert reg["status"] == "registered"
    assert "custom-http-mcp" in hub.servers
    assert hub._resolve_command("{python}") != "{python}"


def test_autonomous_will_daily_cycle(tmp_path):
    engine = AutonomousWillEngine(project_root=tmp_path)
    res = engine.run_daily_cycle()
    assert res["status"] == "completed"
    assert res["tasks_executed"] >= 4
    recent = engine.get_recent_actions(limit=5)
    assert len(recent) >= 4


def test_context_grasp_intent_media_and_tab_protection():
    # 1. Movie Seek parsing
    is_rel, secs = parse_timestamp_seconds("23:00")
    assert is_rel is False
    assert secs == 1380.0

    intent_seek = parse_user_intent("skip the movie to timestamp 23:00")
    assert intent_seek["intent"] == "seek_media"
    assert intent_seek["seconds"] == 1380.0

    # 2. Exclusion parsing for tab safety
    intent_keep = parse_user_intent("close all tabs except Michael Jackson Wikipedia")
    assert intent_keep["intent"] == "close_except"
    assert "michael jackson wikipedia" in intent_keep["exclude_title"].lower()

    # 3. Simulated browser tab loop ensuring Michael Jackson Wikipedia is NEVER closed
    class _MockBrowserAgent:
        def __init__(self):
            self.tabs = ["Michael Jackson - Wikipedia", "GitHub Dashboard", "YouTube"]
            self.idx = 0
            self.closed = []

        def get_active_window(self):
            return f"{self.tabs[self.idx]} - Firefox"

        def press_hotkey(self, keys):
            if keys == "ctrl+tab":
                self.idx = (self.idx + 1) % len(self.tabs)
            elif keys == "ctrl+w":
                removed = self.tabs.pop(self.idx)
                self.closed.append(removed)
                if self.idx >= len(self.tabs):
                    self.idx = 0

    mock_agent = _MockBrowserAgent()
    res = manage_browser_tab(
        action="close_except",
        exclude_title="Michael Jackson",
        agent=mock_agent,
    )
    assert "Michael Jackson - Wikipedia" in mock_agent.tabs
    assert "Michael Jackson - Wikipedia" not in mock_agent.closed
    assert "GitHub Dashboard" in mock_agent.closed


def test_memory_store_localized_trigram_fallback(tmp_path):
    ms = MemoryStore(path=str(tmp_path / "mem.db"))
    ms.remember("Sovereign architecture upgrades completed cleanly", category="system", tags=["architecture"])
    results = ms.recall("architectur upgrad")
    assert len(results) >= 1
    assert "Sovereign" in results[0]["content"]


def test_cognitive_volition_recursive_cycle(tmp_path):
    engine = CognitiveVolitionEngine(project_root=tmp_path)
    res = engine.run_recursive_reflection_cycle(depth=2)
    assert res["depth"] == 2
    assert len(res["cycles"]) == 2
    assert len(res["cycles"][0]["judgments"]) >= 1
    assert len(res["cycles"][0]["outcomes"]) >= 1

    journal = engine.get_journal(limit=5)
    assert len(journal) >= 1
    assert (tmp_path / "data" / "volition_weights.json").is_file()


def test_credential_inventory_and_stage(tmp_path):
    (tmp_path / "config").mkdir(parents=True, exist_ok=True)
    (tmp_path / "config" / "mcp_servers.json").write_text(
        json.dumps({"mcpServers": {"github": {"enabled": False, "env": {"GITHUB_PERSONAL_ACCESS_TOKEN": ""}}}}),
        encoding="utf-8",
    )
    mgr = CredentialInventoryManager(project_root=tmp_path)
    inv = mgr.audit_inventory()
    assert "pending_prompts" in inv
    assert inv["missing_count"] >= 1

    staged = mgr.stage_credential("GITHUB_PERSONAL_ACCESS_TOKEN", "ghp_test_dummy_token_value")
    assert staged["status"] == "staged"
    assert staged["enabled_mcp_server"] == "github"
    updated_cfg = json.loads((tmp_path / "config" / "mcp_servers.json").read_text(encoding="utf-8"))
    assert updated_cfg["mcpServers"]["github"]["enabled"] is True


def test_document_publisher_md_and_tex_without_pdflatex(tmp_path):
    pdf_out = tmp_path / "bio.pdf"
    res = DocumentPublisher.create_pdf_document(
        title="Test Document",
        markdown_content="# Test Biography\n\nRendered cleanly without pdflatex.",
        output_path=str(pdf_out),
    )
    assert res["status"] == "success"
    assert pdf_out.is_file()
    assert pdf_out.stat().st_size > 200

    tex_in = tmp_path / "sample.tex"
    tex_in.write_text(r"\section{Intro} Hello LaTeX without pdflatex.", encoding="utf-8")
    res_tex = DocumentPublisher.compile_to_pdf(str(tex_in))
    assert res_tex["status"] == "success"
    assert (tmp_path / "sample.pdf").is_file()

    weasy_pdf = tmp_path / "weasy.pdf"
    md_in = tmp_path / "sample.md"
    md_in.write_text("# Sample\n\nWeasyPrint verification.", encoding="utf-8")
    res_weasy = DocumentPublisher._compile_with_pandoc_weasyprint(md_in, weasy_pdf, title="Weasy Test")
    if res_weasy.get("status") != "unavailable":
        assert res_weasy["status"] == "success"
        assert res_weasy["backend"] == "pandoc_weasyprint"
        assert weasy_pdf.is_file() and weasy_pdf.stat().st_size > 200

    from core.file_search import FileSearchEngine
    missing_open = FileSearchEngine.open_file(str(tmp_path / "nonexistent.pdf"))
    assert missing_open["status"] == "error"
    empty_pdf = tmp_path / "empty.pdf"
    empty_pdf.write_bytes(b"")
    empty_open = FileSearchEngine.open_file(str(empty_pdf))
    assert empty_open["status"] == "error"


def test_victor_mini_orb_and_minimize_verification():
    from core.gemini_live import VictorLiveAgent
    modes = []
    agent = VictorLiveAgent(initialize_client=False, on_window_mode_change=lambda m: modes.append(m))
    res_mini = agent.minimize_window("VICTOR AI")
    assert "compact" in res_mini
    assert modes == ["compact"]
    # Second minimize while already in compact orb hides orb to tray cleanly
    res_orb = agent.minimize_window("orb")
    assert modes == ["compact", "hidden"]
    assert "hidden" in res_orb
    res_win = agent.set_victor_window_mode("windowed")
    assert "windowed" in res_win
    assert modes == ["compact", "hidden", "windowed"]


def test_fs_delete_path_artifacts_and_glob(tmp_path):
    from core.gemini_live import VictorLiveAgent
    agent = VictorLiveAgent(initialize_client=False)
    md_f = tmp_path / "Michael_Jackson_Draft.md"
    pdf_f = tmp_path / "Michael_Jackson_Draft.pdf"
    md_f.write_text("# draft", encoding="utf-8")
    pdf_f.write_bytes(b"%PDF-1.4\n%%EOF\n")
    res = agent.fs_delete_path(str(tmp_path / "Michael_Jackson_Draft.*"))
    assert "Deleted file" in res
    assert not md_f.exists()
    assert not pdf_f.exists()


def test_mcphub_github_native_tools_and_empty_env_preserve(tmp_path, monkeypatch):
    mcp_cfg = tmp_path / "mcp_servers.json"
    hub = MCPHub(config_path=str(mcp_cfg))
    names = {fn.__name__ for fn in hub.get_callable_tools()}
    assert {"mcp_github_get_repo", "mcp_github_whoami", "mcp_github_list_repos", "mcp_github_create_issue"}.issubset(names)
    monkeypatch.setenv("GITHUB_PERSONAL_ACCESS_TOKEN", "")
    hub_no_tok = MCPHub(config_path=str(mcp_cfg))
    monkeypatch.setattr(hub_no_tok, "_github_token", lambda: "")
    whoami = json.loads(hub_no_tok.mcp_github_whoami())
    assert whoami["status"] == "unconfigured"




