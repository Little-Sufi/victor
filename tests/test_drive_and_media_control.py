"""Comprehensive unit tests for VICTOR smart drive discovery, file search, self-muting, and media player control."""

import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core.file_search import FileSearchEngine
from core.gemini_live import VictorLiveAgent
from core.tool_registry import ToolRuntime


def test_file_search_engine_drives():
    drives = FileSearchEngine.get_available_drives()
    assert isinstance(drives, list)
    assert len(drives) > 0
    mountpoints = [d["mountpoint"] for d in drives]
    assert "/" in mountpoints
    # Check that labels are strings and free_gb is numeric
    for d in drives:
        assert isinstance(d["label"], str)
        assert isinstance(d["mountpoint"], str)
        assert d["free_gb"] >= 0.0


def test_file_search_engine_resolve_target_location():
    # Fuzzy matching for "Games drive" or "games"
    resolved_games = FileSearchEngine.resolve_target_location("Games drive")
    # On this machine, /run/media/amkc/GAMES should be resolved if mounted
    if os.path.isdir("/run/media/amkc/GAMES"):
        assert "/run/media/amkc/GAMES" in resolved_games or "GAMES" in resolved_games

    # Resolving standard folders
    home = str(Path.home())
    assert FileSearchEngine.resolve_target_location("home") == home
    assert FileSearchEngine.resolve_target_location("downloads") == str(Path.home() / "Downloads")
    assert FileSearchEngine.resolve_target_location("videos") == str(Path.home() / "Videos")


def test_file_search_engine_search_luffy_no_duplicates():
    # Search specifically for Luffy in Games drive
    results = FileSearchEngine.search_files("Luffy", "Games drive")
    assert isinstance(results, list)
    if os.path.exists("/run/media/amkc/GAMES/luffy mix.webm"):
        assert len(results) >= 1
        assert any("luffy mix.webm" in r["name"] for r in results)
        # Ensure no duplicates
        paths = [r["path"] for r in results]
        assert len(paths) == len(set(paths)), f"Duplicate paths found in results: {paths}"


def test_agent_mute_self():
    agent = VictorLiveAgent(initialize_client=False)
    assert not agent.is_voice_muted

    # Mute voice
    res = agent.mute_self(True)
    assert agent.is_voice_muted
    assert "muted" in res.lower()

    # Unmute voice
    res_unmute = agent.mute_self(False)
    assert not agent.is_voice_muted
    assert "unmuted" in res_unmute.lower()


def test_agent_drive_and_file_search_tools():
    agent = VictorLiveAgent(initialize_client=False)
    drives_res = agent.list_drives()
    assert "Available Drives" in drives_res or "Root" in drives_res

    # Search for luffy
    search_res = agent.search_files("luffy", "Games drive")
    assert isinstance(search_res, str)
    if os.path.exists("/run/media/amkc/GAMES/luffy mix.webm"):
        assert "luffy mix.webm" in search_res
        assert "/run/media/amkc/GAMES" in search_res


def test_agent_open_file_tracking():
    agent = VictorLiveAgent(initialize_client=False)
    test_file = Path(__file__).resolve().parent.parent / "main.py"
    assert test_file.exists()

    with patch("subprocess.Popen") as mock_popen, patch("os.startfile", create=True):
        res = agent.open_file(str(test_file))
        assert "Successfully opened" in res
        assert agent._last_opened_media is not None
        assert agent._last_opened_media["path"] == str(test_file)
        assert agent._last_opened_media["name"] == "main.py"


def test_close_media_player_with_mock_process():
    agent = VictorLiveAgent(initialize_client=False)
    # Set tracked media
    agent._last_opened_media = {
        "path": "/run/media/amkc/GAMES/luffy mix.webm",
        "name": "luffy mix.webm",
        "type": "video",
        "opened_at": time.time(),
    }

    mock_proc = MagicMock()
    mock_proc.info = {
        "pid": 99999,
        "name": "showtime",
        "cmdline": ["/usr/bin/python3", "/usr/bin/showtime", "/run/media/amkc/GAMES/luffy mix.webm"],
    }

    with patch("psutil.process_iter", return_value=[mock_proc]):
        res = agent.close_media_player("playing video")
        assert mock_proc.terminate.called
        assert "Successfully closed" in res or "showtime" in res
        assert agent._last_opened_media is None


def test_close_application_dispatches_to_media_player():
    agent = VictorLiveAgent(initialize_client=False)
    with patch.object(agent, "close_media_player", return_value="Successfully closed video player.") as mock_cmp:
        res = agent.close_application("playing video")
        assert mock_cmp.called
        assert "Successfully closed video player." in res


def test_tool_runtime_registers_new_tools():
    agent = VictorLiveAgent(initialize_client=False)
    runtime = ToolRuntime(agent)
    assert "close_media_player" in runtime.tools
    assert "mute_self" in runtime.tools
    assert "list_drives" in runtime.tools
    assert "search_files" in runtime.tools
    assert "open_file" in runtime.tools
