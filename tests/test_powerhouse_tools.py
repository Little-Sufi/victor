"""Unit tests for VICTOR Powerhouse Tools.

Tests:
1. FileSystemController (read, write, append, list, info, search).
2. SystemInfo (report, CPU, memory, disk, uptime).
3. NetworkUtils (local IP, hostname, interfaces).
4. EnvManager (get, set, unset, list).
5. FileWatcher (start, poll, stop).
6. ToolRuntime integration (executes via runtime).
"""

import os
import tempfile
import pytest

from core.gemini_live import VictorLiveAgent
from core.tool_registry import ToolRuntime
from core.filesystem import FileSystemController
from core.system_info import SystemInfo
from core.network_utils import NetworkUtils
from core.env_manager import EnvManager
from core.file_watcher import FileWatcher


def test_filesystem_controller():
    with tempfile.TemporaryDirectory() as tmpdir:
        fs = FileSystemController(base_dir=tmpdir)

        # Write & Read
        test_file = os.path.join(tmpdir, "test.txt")
        write_res = fs.write_file("test.txt", "Hello Victor")
        assert "Wrote" in write_res
        assert os.path.exists(test_file)

        content = fs.read_file("test.txt")
        assert "Hello Victor" in content

        # Append
        fs.append_file("test.txt", "\nSecond line")
        content2 = fs.read_file("test.txt")
        assert "Second line" in content2

        # List directory
        listing = fs.list_directory(".")
        assert "test.txt" in listing

        # File info
        info = fs.file_info("test.txt")
        assert "Size:" in info

        # Search files
        found = fs.search_files("*.txt", ".")
        assert "test.txt" in found


def test_system_info():
    sys_info = SystemInfo()
    report = sys_info.get_full_report()
    assert "EXECUTIVE SYSTEM STATUS REPORT" in report
    assert "CPU" in report
    assert "MEMORY" in report

    cpu = sys_info.get_cpu_summary()
    assert "CPU" in cpu

    mem = sys_info.get_memory_summary()
    assert "RAM" in mem or "Memory" in mem or "used" in mem

    uptime = sys_info.get_uptime_summary()
    assert "up" in uptime.lower()


def test_network_utils():
    net = NetworkUtils()
    hostname = net.get_hostname()
    assert "Hostname:" in hostname

    interfaces = net.get_network_interfaces()
    assert "Network interfaces:" in interfaces


def test_env_manager():
    with tempfile.TemporaryDirectory() as tmpdir:
        store_path = os.path.join(tmpdir, "env_store.json")
        env = EnvManager(config_path=store_path)

        res = env.set("VICTOR_TEST_VAR", "active_test_val", persist=True)
        assert "active_test_val" in res
        assert env.get("VICTOR_TEST_VAR") == "active_test_val"

        lst = env.list(prefix="VICTOR_TEST")
        assert "VICTOR_TEST_VAR" in lst

        env.unset("VICTOR_TEST_VAR")
        assert env.get("VICTOR_TEST_VAR") != "active_test_val"


def test_file_watcher():
    with tempfile.TemporaryDirectory() as tmpdir:
        fw = FileWatcher()
        start_msg = fw.start(tmpdir)
        assert "started on" in start_msg
        assert "fw_" in start_msg

        # Create a file
        new_file = os.path.join(tmpdir, "watched.txt")
        with open(new_file, "w") as f:
            f.write("watching")

        poll_res = fw.poll_events()
        assert isinstance(poll_res, str)

        stop_res = fw.stop()
        assert "stopped" in stop_res.lower()


def test_powerhouse_runtime_integration():
    agent = VictorLiveAgent(initialize_client=False)
    runtime = ToolRuntime(agent)

    # Check that tools exist in runtime
    for tool_name in (
        "fs_read_file", "fs_write_file", "fs_list_directory",
        "sys_full_report", "sys_uptime_summary",
        "power_cancel_shutdown",
        "net_hostname", "net_interfaces",
        "env_get", "env_set",
        "fw_start", "fw_poll", "fw_stop"
    ):
        assert tool_name in runtime.tools

    # Execute sync through runtime
    host_res = runtime.execute_sync("net_hostname")
    assert "Hostname:" in host_res

    uptime_res = runtime.execute_sync("sys_uptime_summary")
    assert "up" in uptime_res.lower()
