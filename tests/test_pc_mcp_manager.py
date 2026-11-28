"""Tests for Victor Native PC Manager MCP Server and MCPHub integration."""

import json
from pathlib import Path
from core.mcp_hub import MCPHub
from core.mcp_servers.pc_manager_server import (
    pc_create_file,
    pc_edit_file,
    pc_read_file,
    pc_delete_path,
    pc_get_telemetry,
    pc_list_processes,
)


def test_pc_create_edit_read_delete_file(tmp_path):
    test_file = tmp_path / "test_doc.md"
    
    # 1. Create
    res_create = json.loads(pc_create_file(str(test_file), "# Initial Header\nContent line."))
    assert res_create["status"] == "success"
    assert test_file.exists()

    # 2. Read
    res_read = json.loads(pc_read_file(str(test_file)))
    assert "Initial Header" in res_read["content"]

    # 3. Edit
    res_edit = json.loads(pc_edit_file(str(test_file), "Initial Header", "Updated Header"))
    assert res_edit["status"] == "success"
    assert res_edit["replacements_made"] == 1

    res_read2 = json.loads(pc_read_file(str(test_file)))
    assert "Updated Header" in res_read2["content"]

    # 4. Delete
    res_del = json.loads(pc_delete_path(str(test_file)))
    assert res_del["status"] == "success"
    assert not test_file.exists()


def test_pc_get_telemetry():
    telemetry = json.loads(pc_get_telemetry())
    assert "cpu_percent" in telemetry
    assert "memory" in telemetry
    assert "disks" in telemetry
    assert len(telemetry["disks"]) > 0


def test_pc_list_processes():
    proc_info = json.loads(pc_list_processes(limit=10))
    assert "processes" in proc_info
    assert len(proc_info["processes"]) > 0
    assert "pid" in proc_info["processes"][0]


def test_mcphub_integration():
    hub = MCPHub()
    summary = hub.get_summary()
    assert summary["status"] == "online"
    assert summary["callable_tools_count"] >= 20
    assert "mcp_pc_create_file" in [f.__name__ for f in hub.get_callable_tools()]
    assert "mcp_pc_get_telemetry" in [f.__name__ for f in hub.get_callable_tools()]
