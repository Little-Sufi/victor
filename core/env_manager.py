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

    _SECRET_KEY_TOKENS = ("key", "secret", "token", "password", "passwd", "auth", "credential")

    @classmethod
    def _is_secret_key(cls, key: str) -> bool:
        lower = key.lower()
        return any(tok in lower for tok in cls._SECRET_KEY_TOKENS)

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with open(self.config_path, "w", encoding="utf-8") as handle:
            json.dump(self._persisted, handle, indent=2, ensure_ascii=False)
        if os.name != "nt":
            try:
                os.chmod(self.config_path, 0o600)
            except OSError:
                pass

    def get(self, key: str) -> str:
        """Read an environment variable (live process value takes priority)."""
        key = key.strip()
        live = os.environ.get(key)
        if live is not None:
            return "[REDACTED]" if self._is_secret_key(key) else live
        with self._lock:
            if key in self._persisted:
                return "[REDACTED]" if self._is_secret_key(key) else self._persisted[key]
        return f"Environment variable '{key}' is not set."

    def set(self, key: str, value: str, persist: bool = False) -> str:
        """Set an environment variable for the current process.

        Args:
            key: Variable name.
            value: Variable value.
            persist: Also write non-secret values to the local config store.
        """
        key = key.strip()
        if not key or "=" in key or "\n" in key or "\r" in key:
            return "Invalid environment variable name."
        os.environ[key] = value
        actually_persisted = False
        if persist and not self._is_secret_key(key):
            with self._lock:
                self._persisted[key] = value
                self._save()
            actually_persisted = True
        display = "[REDACTED]" if self._is_secret_key(key) else value
        note = "(persisted)" if actually_persisted else "(session only)"
        return f"Set {key}={display} {note}."

    def unset(self, key: str) -> str:
        """Remove an environment variable from the current process."""
        key = key.strip()
        removed = os.environ.pop(key, None)
        with self._lock:
            existed_persisted = self._persisted.pop(key, None) is not None
            if existed_persisted:
                self._save()
        if removed is not None or existed_persisted:
            return f"Unset {key}."
        return f"Environment variable '{key}' was not set."

    def list(self, prefix: str = "") -> str:
        """List environment variables, optionally filtered by prefix (secrets masked)."""
        with self._lock:
            merged = dict(self._persisted)
        merged.update(os.environ)
        items = [(k, v) for k, v in merged.items() if k.startswith(prefix)]
        items.sort()
        if not items:
            return f"No environment variables matching '{prefix}'." if prefix else "No environment variables set."
        lines = [f"Environment variables ({len(items)}):"]
        for k, v in items:
            if self._is_secret_key(k):
                display = "[REDACTED]"
            else:
                display = v if len(v) <= 60 else v[:57] + "..."
            lines.append(f"  {k}={display}")
        return "\n".join(lines)

    def load_from_file(self, path: str, persist: bool = False) -> str:
        """Bulk-load environment variables from a .env-style file into the current process."""
        target = os.path.abspath(os.path.expanduser(path))
        if not os.path.isfile(target):
            return f"File not found: {target}"
        count = 0
        persisted_count = 0
        with open(target, "r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip().strip('"').strip("'")
                value = value.strip().strip('"').strip("'")
                if not key or "\n" in key or "\r" in key:
                    continue
                os.environ[key] = value
                if persist and not self._is_secret_key(key):
                    with self._lock:
                        self._persisted[key] = value
                    persisted_count += 1
                count += 1
        if persisted_count:
            with self._lock:
                self._save()
        return f"Loaded {count} environment variables from {target} (session only for secrets)."


__all__ = ["EnvManager"]
