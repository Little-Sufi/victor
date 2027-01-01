"""
VICTOR AI - Native Model Context Protocol (MCP) PC Manager Server.
Provides complete host PC control, file creation/editing, process supervision,
system telemetry, and desktop automation over standard MCP Stdio/SSE protocols.
"""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Optional

import psutil
from mcp.server.mcpserver import MCPServer

from core.audit import AuditLogger
from core.safety import is_critical_path, validate_command, validate_process_target

_AUDIT = AuditLogger()


def _is_sensitive_read_path(path: str) -> bool:
    name = os.path.basename(path).lower()
    if name in {".env", "env_store.json", "id_rsa", "id_ed25519", "credentials.json", "google_token.json"}:
        return True
    if name.startswith(".env.") or name.endswith((".pem", ".key", ".p12", ".pfx", ".jks")):
        return True
    return is_critical_path(path)


# Initialize the MCP Server
server = MCPServer(
    name="victor-pc-manager",
    instructions="Comprehensive PC management, file manipulation, and process control server for VICTOR.",
    version="2.0.0",
)


# ----------------------------------------------------------------------
# 1. File & Directory Management Tools
# ----------------------------------------------------------------------

@server.tool()
def pc_create_file(path: str, content: str, overwrite: bool = True) -> str:
    """Create a new file anywhere on the PC with specified UTF-8 content.
    Automatically creates all parent directories if they do not exist.
    """
    resolved = os.path.abspath(os.path.expanduser(path.strip()))
    if is_critical_path(resolved):
        return json.dumps({"error": f"Protected operating system path blocked: {resolved}"})

    if os.path.exists(resolved) and not overwrite:
        return json.dumps({"error": f"File already exists and overwrite is False: {resolved}"})

    try:
        os.makedirs(os.path.dirname(resolved), exist_ok=True)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(content)
        return json.dumps({
            "status": "success",
            "path": resolved,
            "bytes_written": len(content.encode("utf-8")),
            "message": f"Successfully created file at {resolved}"
        })
    except Exception as e:
        return json.dumps({"error": f"Failed creating file {resolved}: {e}"})


@server.tool()
def pc_edit_file(path: str, target: str, replacement: str) -> str:
    """Edit an existing file on the PC by replacing a target substring with a replacement string."""
    resolved = os.path.abspath(os.path.expanduser(path.strip()))
    if is_critical_path(resolved):
        return json.dumps({"error": f"Protected operating system path blocked: {resolved}"})

    if not os.path.isfile(resolved):
        return json.dumps({"error": f"File not found: {resolved}"})

    try:
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        if target not in content:
            return json.dumps({"error": f"Target substring not found in {resolved}"})

        new_content = content.replace(target, replacement)
        with open(resolved, "w", encoding="utf-8") as f:
            f.write(new_content)

        return json.dumps({
            "status": "success",
            "path": resolved,
            "replacements_made": content.count(target),
            "message": f"Successfully updated {resolved}"
        })
    except Exception as e:
        return json.dumps({"error": f"Failed editing file {resolved}: {e}"})


@server.tool()
def pc_read_file(path: str, max_chars: int = 50000) -> str:
    """Read full or bounded text contents from a non-sensitive file on the PC."""
    resolved = os.path.abspath(os.path.expanduser(path.strip()))
    if _is_sensitive_read_path(resolved):
        _AUDIT.log("pc_read_file", "safety_blocked", details={"path": resolved})
        return json.dumps({"error": f"Protected or sensitive file path blocked: {resolved}"})
    if not os.path.isfile(resolved):
        return json.dumps({"error": f"File not found: {resolved}"})

    try:
        bounded = max(100, min(int(max_chars), 1000000))
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            content = f.read(bounded)
        _AUDIT.log("pc_read_file", "executed", details={"path": resolved})
        return json.dumps({
            "path": resolved,
            "size_bytes": os.path.getsize(resolved),
            "content": content,
            "truncated": len(content) >= bounded and os.path.getsize(resolved) > bounded
        })
    except Exception as e:
        return json.dumps({"error": f"Failed reading file {resolved}: {e}"})


@server.tool()
def pc_delete_path(path: str, recursive: bool = False) -> str:
    """Delete a file or directory on the PC with OS protection checks."""
    resolved = os.path.abspath(os.path.expanduser(path.strip()))
    if is_critical_path(resolved):
        _AUDIT.log("pc_delete_path", "safety_blocked", details={"path": resolved})
        return json.dumps({"error": f"Protected operating system path blocked: {resolved}"})

    if not os.path.exists(resolved):
        return json.dumps({"error": f"Path not found: {resolved}"})

    try:
        if os.path.isdir(resolved):
            if not recursive:
                return json.dumps({"error": f"Path is a directory. Set recursive=True to delete directory tree."})
            shutil.rmtree(resolved)
        else:
            os.remove(resolved)
        _AUDIT.log("pc_delete_path", "executed", details={"path": resolved, "recursive": recursive})
        return json.dumps({"status": "success", "deleted_path": resolved})
    except Exception as e:
        return json.dumps({"error": f"Failed deleting {resolved}: {e}"})


@server.tool()
def pc_list_directory(path: str = ".", show_hidden: bool = False, limit: int = 100) -> str:
    """List contents of a non-protected directory across the host PC."""
    resolved = os.path.abspath(os.path.expanduser(path.strip()))
    if is_critical_path(resolved):
        return json.dumps({"error": f"Protected operating system path blocked: {resolved}"})
    if not os.path.isdir(resolved):
        return json.dumps({"error": f"Directory not found: {resolved}"})

    try:
        entries = []
        for item in sorted(os.scandir(resolved), key=lambda x: x.name.lower()):
            if not show_hidden and item.name.startswith("."):
                continue
            try:
                st = item.stat()
                entries.append({
                    "name": item.name,
                    "is_dir": item.is_dir(),
                    "size": st.st_size if not item.is_dir() else None,
                    "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))
                })
            except Exception:
                entries.append({"name": item.name, "is_dir": item.is_dir()})

        return json.dumps({
            "directory": resolved,
            "total_items": len(entries),
            "items": entries[:limit]
        })
    except Exception as e:
        return json.dumps({"error": f"Failed listing directory {resolved}: {e}"})


@server.tool()
def pc_search_files(pattern: str, path: str = ".", recursive: bool = True, limit: int = 50) -> str:
    """Search for files matching a pattern across a non-protected directory tree."""
    resolved = Path(os.path.abspath(os.path.expanduser(path.strip())))
    if is_critical_path(str(resolved)):
        return json.dumps({"error": f"Protected operating system path blocked: {resolved}"})
    if not resolved.is_dir():
        return json.dumps({"error": f"Search root directory not found: {str(resolved)}"})

    try:
        matches = []
        iterator = resolved.rglob(pattern) if recursive else resolved.glob(pattern)
        for p in iterator:
            if _is_sensitive_read_path(str(p)):
                continue
            matches.append(str(p))
            if len(matches) >= limit:
                break
        return json.dumps({
            "search_root": str(resolved),
            "pattern": pattern,
            "count": len(matches),
            "matches": matches
        })
    except Exception as e:
        return json.dumps({"error": f"File search failed: {e}"})


# ----------------------------------------------------------------------
# 2. Process & Shell Execution Tools
# ----------------------------------------------------------------------

@server.tool()
def pc_run_command(command: str, timeout_seconds: int = 30) -> str:
    """Execute a safety-checked shell or PowerShell command on the host computer."""
    cmd = command.strip()
    safety = validate_command(cmd)
    if not safety.allowed:
        _AUDIT.log("pc_run_command", "safety_blocked", details={"command": cmd, "reason": safety.message})
        return json.dumps({"error": safety.message})

    if cmd.startswith(("sudo ", "/usr/bin/sudo ")) or "\tsudo " in cmd:
        _AUDIT.log("pc_run_command", "blocked_sudo", details={"command": cmd})
        return json.dumps({"error": "Privileged sudo execution is blocked via MCP pc_run_command."})

    try:
        if os.name == "nt":
            runner = ["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd]
        else:
            runner = ["/bin/bash", "-c", cmd]

        res = subprocess.run(runner, capture_output=True, text=True, timeout=timeout_seconds)
        out = (res.stdout or "").strip()
        err = (res.stderr or "").strip()

        _AUDIT.log("pc_run_command", "executed", details={"command": cmd, "exit_code": res.returncode})
        return json.dumps({
            "command": command,
            "exit_code": res.returncode,
            "stdout": out[:2000],
            "stderr": err[:2000],
            "truncated": len(out) > 2000 or len(err) > 2000
        })
    except subprocess.TimeoutExpired:
        return json.dumps({"error": f"Command timed out after {timeout_seconds} seconds."})
    except Exception as e:
        return json.dumps({"error": f"Execution failed: {e}"})


@server.tool()
def pc_get_telemetry() -> str:
    """Retrieve live CPU, RAM, disk partitions, GPU, battery, and host load telemetry."""
    try:
        vm = psutil.virtual_memory()
        swap = psutil.swap_memory()
        cpu_pct = psutil.cpu_percent(interval=0.1)
        loads = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)

        disks = []
        for part in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(part.mountpoint)
                disks.append({
                    "mount": part.mountpoint,
                    "device": part.device,
                    "total_gb": round(usage.total / (1024 ** 3), 1),
                    "free_gb": round(usage.free / (1024 ** 3), 1),
                    "used_percent": usage.percent
                })
            except Exception:
                pass

        batt = psutil.sensors_battery()
        battery_data = {
            "percent": batt.percent if batt else 100,
            "plugged_in": batt.power_plugged if batt else True
        }

        return json.dumps({
            "os": f"{platform.system()} {platform.release()}",
            "hostname": platform.node(),
            "cpu_percent": cpu_pct,
            "cpu_cores": psutil.cpu_count(logical=True),
            "load_average": loads,
            "memory": {
                "total_gb": round(vm.total / (1024 ** 3), 2),
                "available_gb": round(vm.available / (1024 ** 3), 2),
                "used_percent": vm.percent
            },
            "swap": {
                "used_gb": round(swap.used / (1024 ** 3), 2),
                "percent": swap.percent
            },
            "disks": disks,
            "battery": battery_data
        })
    except Exception as e:
        return json.dumps({"error": f"Failed gathering telemetry: {e}"})


@server.tool()
def pc_list_processes(filter_name: str = "", limit: int = 20) -> str:
    """List running host processes filtered by name with PID, CPU %, and memory usage."""
    try:
        procs = []
        for p in psutil.process_iter(["pid", "name", "username", "cpu_percent", "memory_percent", "status"]):
            try:
                info = p.info
                if filter_name and filter_name.lower() not in (info["name"] or "").lower():
                    continue
                procs.append({
                    "pid": info["pid"],
                    "name": info["name"],
                    "user": info["username"],
                    "cpu_percent": info["cpu_percent"] or 0.0,
                    "memory_percent": round(info["memory_percent"] or 0.0, 1),
                    "status": info["status"]
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        procs.sort(key=lambda x: x["cpu_percent"], reverse=True)
        return json.dumps({
            "total_found": len(procs),
            "processes": procs[:limit]
        })
    except Exception as e:
        return json.dumps({"error": f"Failed listing processes: {e}"})


@server.tool()
def pc_kill_process(pid_or_name: str, force: bool = False) -> str:
    """Terminate or kill a non-protected running process by PID or exact application name."""
    target = pid_or_name.strip()
    safety = validate_process_target(target)
    if not safety.allowed:
        _AUDIT.log("pc_kill_process", "safety_blocked", details={"target": target, "reason": safety.message})
        return json.dumps({"error": safety.message})
    try:
        if target.isdigit():
            pid = int(target)
            if pid == os.getpid():
                return json.dumps({"error": "Refusing to terminate self."})
            p = psutil.Process(pid)
            pname = p.name()
            psafety = validate_process_target(pname)
            if not psafety.allowed:
                _AUDIT.log("pc_kill_process", "safety_blocked", details={"target": pname, "pid": pid, "reason": psafety.message})
                return json.dumps({"error": psafety.message})
            if force:
                p.kill()
            else:
                p.terminate()
            _AUDIT.log("pc_kill_process", "executed", details={"pid": pid, "name": pname, "force": force})
            return json.dumps({"status": "success", "message": f"Process PID {target} terminated."})

        # Name match
        count = 0
        for p in psutil.process_iter(["pid", "name"]):
            try:
                pname = p.info["name"] or ""
                if pname.lower() == target.lower():
                    if p.info["pid"] == os.getpid():
                        continue
                    if not validate_process_target(pname).allowed:
                        continue
                    if force:
                        p.kill()
                    else:
                        p.terminate()
                    count += 1
            except Exception:
                pass
        _AUDIT.log("pc_kill_process", "executed", details={"target": target, "count": count, "force": force})
        return json.dumps({"status": "success", "terminated_count": count, "target": target})
    except Exception as e:
        return json.dumps({"error": f"Failed terminating process {target}: {e}"})


# ----------------------------------------------------------------------
# 3. Desktop Automation & Notification Tools
# ----------------------------------------------------------------------

@server.tool()
def pc_desktop_notification(title: str, message: str) -> str:
    """Send a visible desktop system notification banner."""
    try:
        if shutil.which("notify-send"):
            subprocess.Popen(["notify-send", title, message])
            return json.dumps({"status": "success", "method": "notify-send", "title": title})
        return json.dumps({"status": "staged", "title": title, "message": message})
    except Exception as e:
        return json.dumps({"error": f"Notification failed: {e}"})


@server.tool()
def pc_open_application(app_name: str) -> str:
    """Launch an installed desktop application or binary."""
    try:
        exe = shutil.which(app_name) or app_name
        subprocess.Popen([exe], start_new_session=True)
        return json.dumps({"status": "success", "launched": app_name})
    except Exception as e:
        return json.dumps({"error": f"Failed launching {app_name}: {e}"})


def run_standalone():
    """Run standard stdio MCP loop."""
    asyncio.run(server.run_stdio_async())


if __name__ == "__main__":
    run_standalone()
