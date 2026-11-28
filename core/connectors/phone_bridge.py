"""Phone Interconnection & Decision Relay Bridge for VICTOR."""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger("victor.phone")


class PhoneBridge:
    """Tracks real queued mobile notifications and decision escalation prompts without fabricated alerts."""

    def __init__(self, device_name: str = "Desktop-Local") -> None:
        self.connected_device = device_name
        self.call_screening_active = True
        self._alerts: list[dict[str, Any]] = []

    def add_alert(self, caller: str, alert_type: str, action_taken: str = "Logged") -> None:
        self._alerts.append({"caller": caller, "type": alert_type, "action_taken": action_taken})

    def check_notifications(self) -> str:
        """Return actual queued notifications (never fabricated missed calls)."""
        return json.dumps({
            "device": self.connected_device,
            "status": "READY",
            "pending_alerts": list(self._alerts),
            "count": len(self._alerts),
        }, indent=2)

    def push_critical_decision(self, title: str, description: str, urgency: str = "HIGH") -> str:
        """Record/dispatch a critical decision notification for explicit user authorization."""
        entry = {"title": title, "description": description, "urgency": urgency}
        self._alerts.append(entry)
        return json.dumps({
            "status": "QUEUED_DECISION_ALERT",
            "device": self.connected_device,
            **entry,
        }, indent=2)
