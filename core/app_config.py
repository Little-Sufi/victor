"""VICTOR Sovereign App Configuration & Dynamic MCP Connection Manager.

Centralizes runtime configuration for:
- Free-Will Autonomous Execution policies and schedules
- Dynamic per-app / per-service MCP connection routing (stdio, sse, streamable_http)
- High-precision input parameters
- Security posture & file integrity monitoring targets
- Cross-platform runtime detection (Windows, Linux, Android/Termux)
"""

from __future__ import annotations

import json
import os
import platform
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any


def get_project_root() -> Path:
    """Returns the writable/bundle root across source runs and PyInstaller frozen builds."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_bundle_root() -> Path:
    """Returns read-only bundled asset root (PyInstaller _MEIPASS or source root)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")).resolve()
    return Path(__file__).resolve().parent.parent


def detect_platform_profile() -> str:
    """Detects execution platform: 'windows', 'android', or 'linux'."""
    if os.name == "nt" or sys.platform.startswith("win"):
        return "windows"
    if "ANDROID_ROOT" in os.environ or "TERMUX_VERSION" in os.environ:
        return "android"
    return "linux"


DEFAULT_VICTOR_CONFIG: dict[str, Any] = {
    "voice_name": "Charon",
    "active_character": "optimus_prime",
    "audio_dsp_effect": "metallic_bass",
    "camera_monitoring_fps": 1.0,
    "description": "Default persistent voice, autonomy, MCP routing, and security profile for VICTOR.",
    "autonomy": {
        "mode": "supervised",
        "auto_execute_daily_tasks": False,
        "heartbeat_seconds": 120,
        "cognitive_volition": False,
        "recursive_reflection_depth": 2,
        "routines": {
            "workspace_storage_sync": False,
            "security_posture_audit": True,
            "business_revenue_pipeline": False,
            "system_health_hygiene": True,
            "executive_daily_briefing": True,
            "recursive_cognitive_reflection": False,
        },
        "quiet_autonomous_logging": True,
    },
    "mcp_connections": {
        "request_timeout_seconds": 15,
        "auto_connect_on_startup": False,
        "fallback_to_native": True,
        "routes": {
            "filesystem_ops": "filesystem",
            "pc_administration": "pc-manager",
            "process_control": "pc-manager",
            "security_audit": "security-posture",
            "business_automation": "business-automation",
            "database_query": "sqlite",
            "knowledge_graph": "memory",
            "cloud_drive": "gdrive",
            "mobile_bridge": "phone-aster",
            "web_search": "brave-search",
            "source_control": "github",
        },
    },
    "input_engine": {
        "bezier_easing": True,
        "move_duration_seconds": 0.16,
        "verify_window_before_click": True,
        "post_click_settle_ms": 50,
    },
    "security": {
        "enable_file_integrity_monitoring": True,
        "enable_socket_audit": True,
        "block_critical_os_paths": True,
        "integrity_watch_paths": [
            "config/victor_settings.json",
            "config/mcp_servers.json",
            "config/permissions.json",
            "core/safety.py",
            "core/permissions.py",
            "core/self_modification.py",
            "core/adaptive_engine.py",
            "core/skill_forge.py",
        ],
    },
}


class VictorConfigManager:
    """Thread-safe configuration loader/writer with deep-merge defaults."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        self.project_root = get_project_root()
        self.bundle_root = get_bundle_root()
        if config_path:
            self.config_path = Path(config_path)
        else:
            self.config_path = self.project_root / "config" / "victor_settings.json"
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {}
        self.reload()

    @staticmethod
    def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        merged = dict(base)
        for key, value in override.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = VictorConfigManager._deep_merge(merged[key], value)
            else:
                merged[key] = value
        return merged

    def reload(self) -> dict[str, Any]:
        loaded: dict[str, Any] = {}
        if self.config_path.is_file():
            try:
                loaded = json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:
                loaded = {}
        elif (self.bundle_root / "config" / "victor_settings.json").is_file():
            try:
                loaded = json.loads(
                    (self.bundle_root / "config" / "victor_settings.json").read_text(encoding="utf-8")
                )
            except Exception:
                loaded = {}

        with self._lock:
            self._data = self._deep_merge(DEFAULT_VICTOR_CONFIG, loaded)
            return dict(self._data)

    def save(self) -> None:
        with self._lock:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self._data, indent=2, ensure_ascii=False) + "\n"
            fd, tmp_path = tempfile.mkstemp(dir=str(self.config_path.parent), suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(payload)
                os.replace(tmp_path, self.config_path)
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise

    def get(self, dotted_key: str = "", default: Any = None) -> Any:
        with self._lock:
            if not dotted_key:
                return dict(self._data)
            cur: Any = self._data
            for part in dotted_key.split("."):
                if not isinstance(cur, dict) or part not in cur:
                    return default
                cur = cur[part]
            return cur

    def set(self, dotted_key: str, value: Any, persist: bool = True) -> dict[str, Any]:
        parts = [p for p in dotted_key.split(".") if p]
        with self._lock:
            if not parts:
                return dict(self._data)
            cur = self._data
            for part in parts[:-1]:
                if part not in cur or not isinstance(cur[part], dict):
                    cur[part] = {}
                cur = cur[part]
            cur[parts[-1]] = value
            if persist:
                self.save()
            return dict(self._data)

    def resolve_mcp_server_for_capability(self, capability: str) -> str:
        """Resolves which MCP server handles a given app capability via config."""
        routes = self.get("mcp_connections.routes", {}) or {}
        return str(routes.get(capability, capability))
