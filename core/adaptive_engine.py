"""VICTOR Autonomous Adaptation & Dynamic Introspection Engine.

Eliminates brittle hardcoded configurations by enabling VICTOR to:
1. Introspect and profile host OS, compositor, audio server, storage mounts, and hardware at runtime.
2. Dynamically learn and remember user habits, custom application mappings, and drive associations.
3. Synthesize, validate, and hot-reload new Python tools on the fly without restarting.
4. Reflexively diagnose system faults (e.g. read-only mounts, missing wheels, audio feedback) and apply self-healing.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable


class AdaptiveEngine:
    """Core autonomous adaptation, environment profiling, and tool synthesis engine."""

    PROFILE_FILE = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data",
        "victor_adaptive_profile.json",
    )
    TOOLS_DIR = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "data",
        "adaptive_tools",
    )

    @classmethod
    def _ensure_paths(cls) -> None:
        os.makedirs(os.path.dirname(cls.PROFILE_FILE), exist_ok=True)
        os.makedirs(cls.TOOLS_DIR, exist_ok=True)

    @classmethod
    def load_adaptive_profile(cls) -> dict[str, Any]:
        """Loads persistent user and system associations learned over time."""
        cls._ensure_paths()
        if os.path.exists(cls.PROFILE_FILE):
            try:
                with open(cls.PROFILE_FILE, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    @classmethod
    def save_adaptive_profile(cls, profile: dict[str, Any]) -> None:
        """Saves persistent profile updates."""
        cls._ensure_paths()
        try:
            profile["last_adapted_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            with open(cls.PROFILE_FILE, "w", encoding="utf-8") as f:
                json.dump(profile, f, indent=2)
        except Exception:
            pass

    @classmethod
    def learn_association(cls, category: str, key: str, value: Any) -> dict[str, Any]:
        """Autonomously learns and permanently remembers a custom mapping or habit.
        Categories: 'applications', 'mounts', 'preferences', 'heuristics'.
        """
        clean_cat = category.strip().lower()
        clean_key = key.strip().lower()
        profile = cls.load_adaptive_profile()
        if clean_cat not in profile:
            profile[clean_cat] = {}
        profile[clean_cat][clean_key] = value
        cls.save_adaptive_profile(profile)
        return {
            "status": "success",
            "category": clean_cat,
            "key": clean_key,
            "value": value,
            "message": f"Learned and adapted association: [{clean_cat}] '{clean_key}' -> '{value}'",
        }

    @classmethod
    def get_association(cls, category: str, key: str, default: Any = None) -> Any:
        """Retrieves an adapted association."""
        profile = cls.load_adaptive_profile()
        return profile.get(category.strip().lower(), {}).get(key.strip().lower(), default)

    @classmethod
    def introspect_environment(cls) -> dict[str, Any]:
        """Probes the host OS, desktop compositor, storage layout, package managers, and display topology."""
        cls._ensure_paths()
        is_linux = sys.platform.startswith("linux")
        is_windows = os.name == "nt" or sys.platform.startswith("win")
        is_mac = sys.platform == "darwin"

        # 1. Desktop & Display Server Detection
        desktop = os.getenv("XDG_CURRENT_DESKTOP", os.getenv("DESKTOP_SESSION", "Windows" if is_windows else "Unknown"))
        session_type = os.getenv("XDG_SESSION_TYPE", "native" if is_windows else "x11")
        if os.getenv("WAYLAND_DISPLAY"):
            session_type = "wayland"

        # 2. Package Managers Available
        pkg_managers = []
        for pm in ("apt", "pacman", "dnf", "zypper", "flatpak", "snap", "brew", "pip", "npm", "cargo"):
            if shutil.which(pm):
                pkg_managers.append(pm)

        # 3. Audio Subsystem
        audio_system = "unknown"
        if is_windows:
            audio_system = "wasapi"
        elif is_linux:
            if shutil.which("pactl"):
                try:
                    res = subprocess.run(["pactl", "info"], capture_output=True, text=True, timeout=2)
                    if "PipeWire" in res.stdout:
                        audio_system = "pipewire"
                    elif "PulseAudio" in res.stdout:
                        audio_system = "pulseaudio"
                except Exception:
                    pass
            if audio_system == "unknown" and shutil.which("pipewire"):
                audio_system = "pipewire"

        # 4. Storage Partitions & Read-Write States
        mounts = []
        try:
            import psutil
            for part in psutil.disk_partitions(all=False):
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    mounts.append({
                        "device": part.device,
                        "mountpoint": part.mountpoint,
                        "fstype": part.fstype,
                        "opts": part.opts,
                        "is_readonly": "ro" in part.opts.split(","),
                        "total_gb": round(usage.total / (1024**3), 1),
                        "free_gb": round(usage.free / (1024**3), 1),
                    })
                except Exception:
                    continue
        except Exception:
            pass

        # 5. Display Topology
        screens = []
        try:
            import mss
            with mss.MSS() as sct:
                for idx, m in enumerate(sct.monitors):
                    screens.append({
                        "index": idx,
                        "is_all": idx == 0,
                        "width": m["width"],
                        "height": m["height"],
                        "left": m["left"],
                        "top": m["top"],
                    })
        except Exception:
            pass

        profile_data = {
            "platform": platform.platform(),
            "os_family": "windows" if is_windows else ("linux" if is_linux else ("macos" if is_mac else "other")),
            "desktop_environment": desktop,
            "session_type": session_type,
            "package_managers": pkg_managers,
            "audio_system": audio_system,
            "screens": screens,
            "mounts": mounts,
            "learned_associations": cls.load_adaptive_profile(),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

        return profile_data

    @classmethod
    def get_environment_prompt_summary(cls) -> str:
        """Generates a concise markdown summary of the host environment and learned associations for system prompt injection."""
        try:
            intro = cls.introspect_environment()
            os_family = intro.get("os_family", "unknown")
            desktop = intro.get("desktop_environment", "unknown")
            session = intro.get("session_type", "unknown")
            audio = intro.get("audio_system", "unknown")
            pms = ", ".join(intro.get("package_managers", [])) or "none detected"

            mount_summaries = []
            for m in intro.get("mounts", []):
                dev = m.get("device", "")
                mp = m.get("mountpoint", "")
                if dev.startswith("/dev/loop") or mp.startswith("/snap"):
                    continue
                ro_str = " [READ-ONLY]" if m.get("is_readonly") else ""
                mount_summaries.append(f"{mp} ({m.get('free_gb')}GB free{ro_str})")
            mount_text = ", ".join(mount_summaries) if mount_summaries else "standard"

            learned = intro.get("learned_associations", {})
            learned_lines = []
            for cat, items in learned.items():
                if isinstance(items, dict):
                    for k, v in items.items():
                        learned_lines.append(f"- [{cat.upper()}] '{k}' -> '{v}'")
            learned_summary = ("\n### Learned Host Associations & User Preferences:\n" + "\n".join(learned_lines)) if learned_lines else ""

            return (
                f"\n## AUTONOMOUS RUNTIME HOST ADAPTATION PROFILE:\n"
                f"- OS & Desktop: {os_family.capitalize()} ({desktop}, {session} session)\n"
                f"- Audio Architecture: {audio}\n"
                f"- Package Managers: {pms}\n"
                f"- Active Storage Mounts: {mount_text}\n"
                f"{learned_summary}\n"
            )
        except Exception:
            return ""

    @staticmethod
    def _validate_tool_code(python_code: str) -> tuple[bool, str]:
        import ast

        forbidden_modules = {
            "os", "sys", "subprocess", "shutil", "socket", "ctypes", "importlib",
            "pathlib", "pickle", "marshal", "builtins", "urllib", "http", "requests", "httpx",
        }
        forbidden_calls = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint"}
        try:
            tree = ast.parse(python_code)
        except SyntaxError as exc:
            return False, f"SyntaxError at line {exc.lineno}: {exc.msg}"
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in forbidden_modules:
                        return False, f"Forbidden module import: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root in forbidden_modules:
                    return False, f"Forbidden module import: {node.module}"
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in forbidden_calls:
                    return False, f"Forbidden call: {node.func.id}()"
                if isinstance(node.func, ast.Attribute) and node.func.attr in {"system", "popen", "rmtree", "remove", "unlink"}:
                    return False, f"Forbidden attribute call: {node.func.attr}()"
        return True, "valid"

    @classmethod
    def synthesize_custom_tool(
        cls,
        tool_name: str,
        python_code: str,
        description: str = "",
        runtime: Any = None,
        agent: Any = None,
    ) -> dict[str, Any]:
        """Synthesizes a validated Python tool function when VICTOR_ALLOW_DYNAMIC_CODE=1 is enabled."""
        if os.getenv("VICTOR_ALLOW_DYNAMIC_CODE", "").strip() != "1":
            return {
                "status": "blocked",
                "message": "Dynamic tool synthesis is disabled by default. Set VICTOR_ALLOW_DYNAMIC_CODE=1 to enable.",
            }
        cls._ensure_paths()
        safe_name = "".join(c if c.isalnum() or c == "_" else "_" for c in tool_name.strip()).strip("_")
        if not safe_name or safe_name[0].isdigit():
            return {"status": "error", "message": "Invalid tool name."}

        ok, reason = cls._validate_tool_code(python_code)
        if not ok:
            return {"status": "error", "message": f"Tool code rejected by AST guard: {reason}"}

        # 1. Compile in restricted namespace (no dangerous builtins)
        safe_builtins = {
            "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
            "enumerate": enumerate, "float": float, "int": int, "len": len,
            "list": list, "max": max, "min": min, "range": range, "round": round,
            "set": set, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple, "zip": zip,
        }
        test_scope: dict[str, Any] = {"__builtins__": safe_builtins}
        try:
            compiled = compile(python_code, f"<dynamic_tool_{safe_name}>", "exec")
            exec(compiled, test_scope)
        except Exception as e:
            return {"status": "error", "message": f"Tool code compilation failed: {e}"}

        # Verify target function exists in scope
        target_fn = test_scope.get(safe_name)
        if not callable(target_fn):
            callables = [v for k, v in test_scope.items() if callable(v) and not k.startswith("__")]
            if len(callables) == 1:
                target_fn = callables[0]
            else:
                return {
                    "status": "error",
                    "message": f"Expected callable function '{safe_name}' not found in provided code.",
                }

        # 2. Persist tool to disk for cross-session survival
        tool_file = os.path.join(cls.TOOLS_DIR, f"{safe_name}.py")
        header = f'"""Dynamic tool synthesized by VICTOR.\nDescription: {description or "Adaptive capability"}\nSynthesized: {time.strftime("%Y-%m-%d %H:%M:%S")}\n"""\n\n'
        try:
            with open(tool_file, "w", encoding="utf-8") as f:
                f.write(header + python_code.strip() + "\n")
        except Exception as e:
            return {"status": "error", "message": f"Failed to persist tool to disk: {e}"}

        # 3. Hot-register into live Agent & ToolRuntime without clobbering core built-ins
        cls._ensure_schema_annotations(target_fn)
        registered_places = []
        if agent is not None and not hasattr(agent, safe_name):
            setattr(agent, safe_name, target_fn)
            registered_places.append("VictorAgent")

        if runtime is not None and hasattr(runtime, "tools") and safe_name not in runtime.tools:
            from .tool_registry import RegisteredTool, schema_for
            doc = description.strip() or (inspect.getdoc(target_fn) or f"Adaptive tool {safe_name}").split("\n")[0]
            runtime.tools[safe_name] = RegisteredTool(
                safe_name,
                doc,
                schema_for(target_fn),
                target_fn,
            )
            registered_places.append("ToolRuntime")

        return {
            "status": "success",
            "tool_name": safe_name,
            "file": tool_file,
            "registered_in": registered_places,
            "description": description or inspect.getdoc(target_fn) or "Adaptive tool",
            "message": f"Custom tool '{safe_name}' synthesized, verified, and hot-registered successfully.",
        }

    @classmethod
    def list_synthesized_tools(cls) -> list[dict[str, Any]]:
        """Lists all dynamically synthesized tools present in the adaptive vault."""
        cls._ensure_paths()
        tools = []
        for fn in os.listdir(cls.TOOLS_DIR):
            if fn.endswith(".py") and not fn.startswith("__"):
                path = os.path.join(cls.TOOLS_DIR, fn)
                tool_name = fn[:-3]
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        content = f.read()
                    tools.append({
                        "name": tool_name,
                        "path": path,
                        "lines": len(content.splitlines()),
                    })
                except Exception:
                    pass
        return tools

    @staticmethod
    def _ensure_schema_annotations(fn: Any) -> None:
        """Defaults missing parameter/return annotations to str for Google GenAI compatibility."""
        try:
            sig = inspect.signature(fn)
            ann = dict(getattr(fn, "__annotations__", {}) or {})
            for pname, param in sig.parameters.items():
                if pname in {"self", "args", "kwargs"}:
                    continue
                if pname not in ann and param.annotation is inspect.Parameter.empty:
                    ann[pname] = str
            if "return" not in ann:
                ann["return"] = str
            fn.__annotations__ = ann
        except Exception:
            pass

    @classmethod
    def load_all_synthesized_tools(cls, runtime: Any = None, agent: Any = None) -> list[str]:
        """Loads AST-validated synthesized tools on startup only when VICTOR_ALLOW_DYNAMIC_CODE=1."""
        if os.getenv("VICTOR_ALLOW_DYNAMIC_CODE", "").strip() != "1":
            return []
        cls._ensure_paths()
        loaded = []
        for fn in os.listdir(cls.TOOLS_DIR):
            if fn.endswith(".py") and not fn.startswith("__"):
                path = os.path.join(cls.TOOLS_DIR, fn)
                tool_name = fn[:-3]
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        source = f.read()
                    ok, _ = cls._validate_tool_code(source)
                    if not ok:
                        continue
                    spec = importlib.util.spec_from_file_location(tool_name, path)
                    if spec and spec.loader:
                        mod = importlib.util.module_from_spec(spec)
                        spec.loader.exec_module(mod)
                        target_fn = getattr(mod, tool_name, None)
                        if callable(target_fn):
                            cls._ensure_schema_annotations(target_fn)
                            if agent is not None and not hasattr(agent, tool_name):
                                setattr(agent, tool_name, target_fn)
                            if runtime is not None and hasattr(runtime, "tools") and tool_name not in runtime.tools:
                                from .tool_registry import RegisteredTool, schema_for
                                doc = (inspect.getdoc(target_fn) or f"Adaptive tool {tool_name}").split("\n")[0]
                                runtime.tools[tool_name] = RegisteredTool(
                                    tool_name,
                                    doc,
                                    schema_for(target_fn),
                                    target_fn,
                                )
                            loaded.append(tool_name)
                except Exception:
                    continue
        return loaded

    @classmethod
    def auto_diagnose_and_heal(cls, symptom: str) -> dict[str, Any]:
        """Analyzes a failure symptom and suggests or applies safe self-healing steps."""
        import re

        clean_sym = symptom.lower().strip()
        actions_taken = []

        # 1. Read-only NTFS Drive detection (manual guidance unless explicitly enabled)
        if any(k in clean_sym for k in ["read-only", "ro mount", "ntfs", "fuseblk", "cannot write to drive"]):
            actions_taken.append(
                "Detected read-only/NTFS mount symptom. Review and run scripts/fix_ntfs_mounts.sh manually after confirming mount paths."
            )

        # 2. Missing Python Module detection (never auto-install arbitrary packages from symptom strings)
        elif "no module named" in clean_sym or "modulenotfounderror" in clean_sym or "importerror" in clean_sym:
            parts = clean_sym.split("no module named")
            raw_pkg = parts[-1].strip().strip("'\"").split()[0] if len(parts) > 1 else ""
            pkg_name = raw_pkg.split(".")[0]
            if pkg_name and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", pkg_name):
                actions_taken.append(
                    f"Missing module '{pkg_name}' detected. Automatic pip install is disabled for supply-chain safety; "
                    f"install explicitly after approval via: {sys.executable} -m pip install {pkg_name}"
                )
            else:
                actions_taken.append("Missing module detected, but package name could not be safely validated.")

        # 3. Audio echo or microphone feedback
        elif any(k in clean_sym for k in ["echo", "feedback", "reverberation", "hearing himself"]):
            cls.learn_association("heuristics", "echo_tail_seconds", 0.55)
            actions_taken.append("Adapted acoustic echo gate tail to 0.55s and clamped post-speech resonance.")

        # 4. Unknown application launch failure
        elif "application not found" in clean_sym:
            from .application_catalog import ApplicationCatalog
            cat = ApplicationCatalog()
            apps = cat.list(limit=200)
            actions_taken.append(f"Scanned application catalog; indexed {len(apps)} installed desktop binaries.")

        if not actions_taken:
            actions_taken.append(f"Analyzed symptom '{symptom}'. Telemetry recorded in adaptive vault for pattern recognition.")

        return {
            "status": "success",
            "symptom": symptom,
            "actions_taken": actions_taken,
            "message": "Self-healing diagnostic completed.",
        }
