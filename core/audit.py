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
    (re.compile(r"(api[_-]?key\s*[=:]\s*)[^\s,;]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(authorization\s*:\s*bearer\s+)[^\s]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(sk-[A-Za-z0-9_-]{8,})"), "[REDACTED]"),
    (re.compile(r"(AIza[A-Za-z0-9_-]{20,})"), "[REDACTED]"),
)


def redact(value: Any) -> Any:
    """Redact common credentials recursively before writing an audit event."""

    if isinstance(value, str):
        result = value
        for pattern, replacement in _SECRET_PATTERNS:
            result = pattern.sub(replacement, result)
        return result
    if isinstance(value, dict):
        return {str(k): redact(v) for k, v in value.items()}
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
                with open(self.path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(event, ensure_ascii=False) + "\n")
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
