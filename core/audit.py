"""Structured audit logging for VICTOR actions.

The assistant is allowed to automate the host, but every permission-sensitive
operation should leave a local, inspectable record.  The logger intentionally
uses JSON Lines so it can be tailed while VICTOR is running and imported into
another analysis tool without a database dependency.
"""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from typing import Any


_SECRET_PATTERNS = (
    (re.compile(r"((?:api[_-]?key|app[_-]?password|password|passwd|secret|access[_-]?token|bot[_-]?token)\s*[=:]\s*)[^\s,;\"']+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(authorization\s*:\s*bearer\s+)[^\s]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"\b((?:sk|rk)[-_](?:live|test|proj)?[-_]?[A-Za-z0-9_-]{8,})"), "[REDACTED]"),
    (re.compile(r"\b(AIza[A-Za-z0-9_-]{20,})"), "[REDACTED]"),
    (re.compile(r"\b(AQ\.[A-Za-z0-9_-]{20,})"), "[REDACTED]"),
    (re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,})"), "[REDACTED]"),
    (re.compile(r"\b(github_pat_[A-Za-z0-9_]{20,})"), "[REDACTED]"),
    (re.compile(r"\b(AKIA[0-9A-Z]{16})"), "[REDACTED]"),
    (re.compile(r"\b(\d{8,10}:[A-Za-z0-9_-]{30,})"), "[REDACTED]"),
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
)
_SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "app_password",
    "password",
    "passwd",
    "secret",
    "client_secret",
    "token",
    "access_token",
    "refresh_token",
    "bot_token",
    "authorization",
    "private_key",
}


def redact(value: Any) -> Any:
    """Redact common credentials recursively before writing an audit event."""

    if isinstance(value, str):
        result = value
        for pattern, replacement in _SECRET_PATTERNS:
            result = pattern.sub(replacement, result)
        return result
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if key_str.lower() in _SENSITIVE_KEYS and isinstance(v, str) and v:
                out[key_str] = "[REDACTED]"
            else:
                out[key_str] = redact(v)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


class AuditLogger:
    """Thread-safe append-only audit logger."""

    def __init__(self, path: str | None = None) -> None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(project_root, "data", "audit.jsonl")
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
        except OSError:
            pass
        self._lock = threading.Lock()

    def log(
        self,
        action: str,
        status: str,
        *,
        actor: str = "victor",
        permission: str | None = None,
        details: Any = None,
    ) -> dict[str, Any]:
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "status": status,
            "actor": actor,
            "permission": permission,
            "details": redact(details or {}),
        }
        with self._lock:
            try:
                is_new = not os.path.exists(self.path)
                with open(self.path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event, ensure_ascii=False) + "\n")
                if is_new and os.name != "nt":
                    try:
                        os.chmod(self.path, 0o600)
                    except OSError:
                        pass
            except OSError:
                pass
        return event

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        """Return the most recent audit events without exposing file internals."""

        limit = max(1, min(int(limit), 500))
        if not os.path.exists(self.path):
            return []
        with self._lock:
            with open(self.path, "r", encoding="utf-8", errors="replace") as handle:
                lines = handle.readlines()[-limit:]
        events: list[dict[str, Any]] = []
        for line in lines:
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return events
