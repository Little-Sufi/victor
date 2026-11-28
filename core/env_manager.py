"""Environment variable management for VICTOR.

Read, set, unset, and list environment variables for the current process
and (optionally) persist them to a local config file for future sessions.
"""

from __future__ import annotations

import os
import json
import threading
from typing import Any


class EnvManager:
    """Environment variable manager for VICTOR."""

    def __init__(self, config_path: str | None = None) -> None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.config_path = config_path or os.path.join(project_root, "config", "env_store.json")
        self._lock = threading.RLock()
        self._persisted: dict[str, str] = self._load()

    def _load(self) -> dict[str, str]:
        try:
            with open(self.config_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return {str(k): str(v) for k, v in data.items() if isinstance(v, str)}
        except (OSError, json.JSONDecodeError):
            return {}

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as handle:
            json.dump(self._persisted, handle, indent=2, ensure_ascii=False)

    def get(self, key: str) -> str:
        """Read an environment variable (live process value takes priority)."""
        live = os.environ.get(key)
        if live is not None:
            return live
        if key in self._persisted:
            return self._persisted[key]
        return f"Environment variable '{key}' is not set."

    def set(self, key: str, value: str, persist: bool = False) -> str:
        """Set an environment variable for the current process.

        Args:
            key: Variable name.
            value: Variable value.
            persist: Also write to the local config store for future sessions.
        """
        key = key.strip()
        os.environ[key] = value
        if persist:
            with self._lock:
                self._persisted[key] = value
                self._save()
        return f"Set {key}={value} {'(persisted)' if persist else '(session only)'}."

    def unset(self, key: str) -> str:
        """Remove an environment variable from the current process."""
        key = key.strip()
        removed = os.environ.pop(key, None)
        with self._lock:
            self._persisted.pop(key, None)
            self._save()
        if removed is not None:
            return f"Unset {key}."
        return f"Environment variable '{key}' was not set."

    def list(self, prefix: str = "") -> str:
        """List environment variables, optionally filtered by prefix."""
        with self._lock:
            merged = dict(self._persisted)
        merged.update(os.environ)
        items = [(k, v) for k, v in merged.items() if k.startswith(prefix)]
        items.sort()
        if not items:
            return f"No environment variables matching '{prefix}'." if prefix else "No environment variables set."
        lines = [f"Environment variables ({len(items)}):"]
        for k, v in items:
            display = v if len(v) <= 60 else v[:57] + "..."
            lines.append(f"  {k}={display}")
        return "\n".join(lines)

    def load_from_file(self, path: str) -> str:
        """Bulk-load environment variables from a .env-style file."""
        target = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(target):
            return f"File not found: {target}"
        count = 0
        with open(target, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip().strip('"').strip("'")
                value = value.strip().strip('"').strip("'")
                os.environ[key] = value
                with self._lock:
                    self._persisted[key] = value
                count += 1
        self._save()
        return f"Loaded {count} environment variables from {target}."


__all__ = ["EnvManager"]
