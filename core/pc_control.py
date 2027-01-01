"""Cross-platform Full PC Control module for VICTOR (Linux, Windows, macOS).

Executes real native OS commands, reads/writes local files cleanly, opens URLs/apps,
collects live hardware telemetry, and never fabricates results.
"""

from __future__ import annotations

import getpass
import json
import os
import platform
import shlex
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, Optional


def get_full_pc_telemetry() -> Dict[str, Any]:
    os_name = platform.system()
    info: Dict[str, Any] = {
        "os": os_name,
        "release": platform.release(),
        "machine": platform.machine(),
        "hostname": socket.gethostname(),
        "user": getpass.getuser(),
        "cwd": os.getcwd(),
        "home": str(Path.home()),
        "cpu_count": os.cpu_count() or 1,
        "timestamp": time.time(),
    }
    try:
        import psutil
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage(str(Path.home()))
        info.update({
            "cpu_percent": psutil.cpu_percent(interval=0.1),
            "ram_percent": vm.percent,
            "ram_used_gb": round(vm.used / (1024 ** 3), 2),
            "ram_total_gb": round(vm.total / (1024 ** 3), 2),
            "disk_percent": disk.percent,
            "disk_free_gb": round(disk.free / (1024 ** 3), 2),
            "uptime_seconds": round(time.time() - psutil.boot_time(), 0),
        })
    except Exception:
        pass
    return info


def run_pc_shell(command: str, cwd: Optional[str] = None, timeout: int = 90) -> Dict[str, Any]:
    """Execute a safety-checked native OS command on Linux bash, macOS zsh/bash, or Windows PowerShell."""
    from core.audit import AuditLogger
    from core.safety import validate_command

    cmd = (command or "").strip()
    if not cmd:
        return {"ok": False, "returncode": 1, "stdout": "", "stderr": "Empty command."}
    safety = validate_command(cmd)
    audit = AuditLogger()
    if not safety.allowed:
        audit.log("run_pc_shell", "safety_blocked", details={"command": cmd, "reason": safety.message})
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": safety.message}
    work_dir = cwd if cwd and os.path.isdir(cwd) else str(Path.home())

    if sys.platform == "win32":
        args: Any = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd]
        shell_name = "powershell"
    elif sys.platform == "darwin":
        shell_bin = "/bin/zsh" if os.path.exists("/bin/zsh") else "/bin/bash"
        args = [shell_bin, "-lc", cmd]
        shell_name = os.path.basename(shell_bin)
    else:
        shell_bin = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"
        args = [shell_bin, "-lc", cmd]
        shell_name = os.path.basename(shell_bin)

    try:
        proc = subprocess.run(args, capture_output=True, text=True, cwd=work_dir, timeout=timeout)
        audit.log("run_pc_shell", "executed", details={"command": cmd, "exit_code": proc.returncode})
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "")[-12000:],
            "stderr": (proc.stderr or "")[-4000:],
            "cwd": work_dir,
            "os": platform.system(),
            "shell": shell_name,
        }
    except subprocess.TimeoutExpired:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": f"Command timed out ({timeout}s).", "cwd": work_dir}
    except Exception as exc:
        return {"ok": False, "returncode": -1, "stdout": "", "stderr": str(exc), "cwd": work_dir}


def control_pc_action(action: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Unified PC control dispatcher (apps, files, URLs, shell, telemetry)."""
    from core.audit import AuditLogger
    from core.safety import is_critical_path

    p = params or {}
    act = (action or "").strip().lower()
    audit = AuditLogger()

    if act == "telemetry":
        return {"ok": True, "telemetry": get_full_pc_telemetry()}

    if act == "shell":
        return run_pc_shell(str(p.get("command") or ""), cwd=p.get("cwd"))

    if act == "open_url":
        url = str(p.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            return {"ok": False, "error": "URL must start with http:// or https://"}
        webbrowser.open(url, new=2)
        audit.log("pc_open_url", "executed", details={"url": url})
        return {"ok": True, "opened_url": url}

    if act == "launch_app":
        app = str(p.get("app") or "").strip()
        if not app:
            return {"ok": False, "error": "Missing app name."}
        try:
            if sys.platform == "win32":
                if os.path.exists(app):
                    os.startfile(app)  # type: ignore[attr-defined]
                else:
                    exe = shutil.which(app)
                    if not exe:
                        return {"ok": False, "error": f"Application not found: {app}"}
                    subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-a", app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                binary = shutil.which(app)
                if not binary and not os.path.isfile(app):
                    return {"ok": False, "error": f"Application not found: {app}"}
                subprocess.Popen([binary or app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            audit.log("pc_launch_app", "executed", details={"app": app})
            return {"ok": True, "launched": app}
        except OSError as exc:
            return {"ok": False, "error": f"Failed launching '{app}': {exc}"}

    if act == "read_file":
        target = Path(str(p.get("path") or "")).expanduser().resolve()
        if is_critical_path(str(target)) or target.name.lower() in {".env", "env_store.json"}:
            return {"ok": False, "error": f"Protected path blocked: {target}"}
        if not target.is_file():
            return {"ok": False, "error": f"File not found: {target}"}
        audit.log("pc_read_file", "executed", details={"path": str(target)})
        return {"ok": True, "path": str(target), "content": target.read_text(encoding="utf-8", errors="replace")[:16000]}

    if act == "write_file":
        target = Path(str(p.get("path") or "")).expanduser().resolve()
        if is_critical_path(str(target)) or target.name.lower() in {".env", "env_store.json"}:
            return {"ok": False, "error": f"Protected path blocked: {target}"}
        target.parent.mkdir(parents=True, exist_ok=True)
        content = str(p.get("content") or "")
        target.write_text(content, encoding="utf-8")
        audit.log("pc_write_file", "executed", details={"path": str(target), "bytes": len(content.encode("utf-8"))})
        return {"ok": True, "path": str(target), "bytes": len(content.encode("utf-8"))}

    return {"ok": False, "error": f"Unsupported PC action: {action}"}
