"""Persistent permission policy for VICTOR host automation.

Actions first pass the hard safety guard in :mod:`core.safety`.  Next,
``config/permissions.json`` policies are enforced: ``deny`` blocks execution,
``allow`` (or an explicit session grant) proceeds immediately, and ``ask``
creates a pending :class:`ApprovalCard` and returns ``approval_required``.
Every decision is audited locally by :mod:`core.audit`.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from .audit import AuditLogger
from .safety import validate_action


DEFAULT_POLICY: dict[str, str] = {
    "read_only": "allow",
    "system_status": "allow",
    "network_access": "allow",
    "financial_guidance": "allow",
    "camera_access": "allow",
    "screen_access": "allow",
    "desktop_control": "allow",
    "scheduling": "allow",
    "process_control": "allow",
    "shell_command": "allow",
    "package_install": "allow",
    "filesystem_write": "allow",
    "code_modification": "allow",
    "financial_execution": "ask",
    "comms_send": "ask",
    "security_audit": "ask",
}


class ApprovalAction(str, Enum):
    ALLOW_ONCE = "allow_once"
    ALWAYS_ALLOW = "always_allow"
    REJECT = "reject"


@dataclass
class ApprovalCard:
    request_id: str
    action_type: str
    title: str
    description: str
    risk_level: str = "medium"  # "low", "medium", "high", "critical"
    details: dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    status: str = "pending"  # "pending", "approved_once", "always_allowed", "rejected"
    resolved_at: float | None = None
    resolution_reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "action_type": self.action_type,
            "title": self.title,
            "description": self.description,
            "risk_level": self.risk_level,
            "details": self.details,
            "created_at": self.created_at,
            "status": self.status,
            "resolved_at": self.resolved_at,
            "resolution_reason": self.resolution_reason,
        }


class ApprovalRequest:
    """A human-in-the-loop approval card future with 3-way resolution."""

    def __init__(self, card: ApprovalCard) -> None:
        self.card = card
        self._event = threading.Event()
        self._future: asyncio.Future[bool] | None = None
        self._decision: bool | None = None
        self._action: ApprovalAction | None = None

    def _ensure_future(self) -> asyncio.Future[bool]:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if self._future is None or self._future.done():
            if loop is not None:
                self._future = loop.create_future()
        elif loop is not None and self._future.get_loop() != loop:
            # Rebind future to active running loop to prevent Task attached to different loop errors
            old_future = self._future
            self._future = loop.create_future()
            if old_future.done():
                try:
                    self._future.set_result(old_future.result())
                except Exception as e:
                    self._future.set_exception(e)
            elif self._decision is not None:
                self._future.set_result(self._decision)

        return self._future

    async def wait_for_decision(self, timeout: float = 300.0) -> bool:
        if self._decision is not None:
            return self._decision
        loop = asyncio.get_running_loop()
        if self._future is None or self._future.done() or self._future.get_loop() != loop:
            self._future = loop.create_future()
        try:
            return await asyncio.wait_for(self._future, timeout=timeout)
        except asyncio.TimeoutError:
            self.resolve(ApprovalAction.REJECT, reason="Approval timed out")
            return False

    def wait_for_decision_sync(self, timeout: float = 300.0) -> bool:
        if self._decision is not None:
            return self._decision
        signaled = self._event.wait(timeout=timeout)
        if not signaled:
            self.resolve(ApprovalAction.REJECT, reason="Approval timed out")
            return False
        return bool(self._decision)

    def resolve(self, action: ApprovalAction | str, reason: str = "") -> bool:
        if isinstance(action, str):
            normalized = action.lower().strip()
            if normalized in {"allow_once", "once", "allow"}:
                action = ApprovalAction.ALLOW_ONCE
            elif normalized in {"always_allow", "always", "whitelist"}:
                action = ApprovalAction.ALWAYS_ALLOW
            else:
                action = ApprovalAction.REJECT

        self._action = action
        self.card.resolved_at = time.time()
        self.card.resolution_reason = reason

        if action == ApprovalAction.ALLOW_ONCE:
            self.card.status = "approved_once"
            self._decision = True
        elif action == ApprovalAction.ALWAYS_ALLOW:
            self.card.status = "always_allowed"
            self._decision = True
        else:
            self.card.status = "rejected"
            self._decision = False

        self._event.set()
        if self._future is not None and not self._future.done():
            try:
                loop = self._future.get_loop()
                if loop.is_running():
                    loop.call_soon_threadsafe(
                        lambda: self._future.set_result(self._decision) if self._future and not self._future.done() else None
                    )
                elif not loop.is_closed():
                    self._future.set_result(self._decision)
            except Exception:
                pass

        return self._decision


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    status: str
    action: str
    request_id: str | None = None
    message: str = ""


class PermissionManager:
    """Load, evaluate, and update VICTOR's permission policy."""

    def __init__(self, path: str | None = None, audit: AuditLogger | None = None) -> None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(project_root, "config", "permissions.json")
        self.audit = audit or AuditLogger()
        self._lock = threading.RLock()
        self._pending: dict[str, dict[str, Any]] = {}
        self._approval_cards: dict[str, ApprovalCard] = {}
        self._approval_requests: dict[str, ApprovalRequest] = {}
        self._approval_listeners: list[Callable[[ApprovalCard], None]] = []
        self._config = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
        except OSError:
            pass
        if not os.path.exists(self.path):
            config = {
                "version": 1,
                "trusted_execution": False,
                "autonomy_enabled": False,
                "policies": DEFAULT_POLICY.copy(),
                "session_grants": [],
            }
            self._write(config)
            return config
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                loaded = json.load(handle)
        except (OSError, json.JSONDecodeError):
            loaded = {}
        policies = DEFAULT_POLICY.copy()
        policies.update(loaded.get("policies", {}))
        return {
            "version": 1,
            "trusted_execution": bool(loaded.get("trusted_execution", False)),
            "autonomy_enabled": bool(loaded.get("autonomy_enabled", False)),
            "policies": policies,
            "session_grants": list(loaded.get("session_grants", [])),
        }

    def _write(self, config: dict[str, Any] | None = None) -> None:
        data = config or self._config
        parent = os.path.dirname(self.path) or "."
        try:
            os.makedirs(parent, exist_ok=True)
            fd, tmp_path = tempfile.mkstemp(dir=parent, suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, indent=2)
                if os.name != "nt":
                    try:
                        os.chmod(tmp_path, 0o600)
                    except OSError:
                        pass
                os.replace(tmp_path, self.path)
            except Exception:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        except OSError:
            pass

    def policy(self, action: str) -> str:
        with self._lock:
            return str(self._config["policies"].get(action, "ask")).lower()

    def check(self, action: str, details: Any = None) -> PermissionDecision:
        """Evaluate an action against hard safety guards and configured policy.

        Order of evaluation:
        1. :mod:`core.safety` hard guard (always blocks destructive commands,
           critical OS paths, and core system processes regardless of grants).
        2. Explicit policy in ``config/permissions.json``:
           - ``deny``: always blocked.
           - ``allow`` or active ``session_grants`` entry: allowed immediately.
           - ``ask`` (or unknown category): creates a pending ApprovalCard and
             returns ``approval_required``.
        """
        action = action.strip().lower()
        payload = details if isinstance(details, dict) else {}
        safety = validate_action(action, payload)
        if not safety.allowed:
            decision = PermissionDecision(False, "safety_blocked", action, message=safety.message)
            self.audit.log(action, decision.status, permission=action, details={"details": payload, "message": safety.message})
            return decision

        with self._lock:
            configured = str(self._config["policies"].get(action, "ask")).lower()
            has_session_grant = action in self._config.get("session_grants", [])

        if configured == "deny":
            decision = PermissionDecision(False, "denied", action, message=f"Action category '{action}' is denied by policy.")
            self.audit.log(action, decision.status, permission=action, details={"details": payload, "policy": configured})
            return decision

        if configured == "allow" or has_session_grant:
            decision = PermissionDecision(True, "allowed", action, message="Action permitted by policy.")
            self.audit.log(action, decision.status, permission=action, details={"details": payload, "policy": configured, "session_grant": has_session_grant})
            return decision

        risk = "high" if action in {"shell_command", "package_install", "financial_execution", "code_modification", "process_control"} else "medium"
        request = self.request_approval(
            action,
            f"Approval required: {action}",
            f"Action '{action}' requires explicit approval before execution.",
            details=payload,
            risk_level=risk,
        )
        decision = PermissionDecision(
            False,
            "approval_required",
            action,
            request_id=request.card.request_id,
            message=f"Approval required for '{action}' (request_id={request.card.request_id}).",
        )
        return decision

    def grant(self, action: str, *, persistent: bool = False, request_id: str = "") -> str:
        action = action.strip().lower()
        if action not in DEFAULT_POLICY and action not in self._config["policies"]:
            raise ValueError(f"Unknown permission category: {action}")
        with self._lock:
            if persistent:
                self._config["policies"][action] = "allow"
                self._write()
            elif action not in self._config["session_grants"]:
                self._config["session_grants"].append(action)
                self._write()
            if request_id:
                self._pending.pop(request_id, None)
        self.audit.log(action, "granted", permission=action, details={"persistent": persistent, "request_id": request_id})
        return f"Permission granted for '{action}' ({'persistent' if persistent else 'this session'})."

    def revoke(self, action: str) -> str:
        action = action.strip().lower()
        with self._lock:
            self._config["session_grants"] = [a for a in self._config.get("session_grants", []) if a != action]
            if action in DEFAULT_POLICY:
                self._config["policies"][action] = DEFAULT_POLICY[action]
            self._write()
        self.audit.log(action, "revoked", permission=action)
        return f"Permission revoked for '{action}'."

    def set_policy(self, action: str, policy: str) -> str:
        action = action.strip().lower()
        policy = policy.strip().lower()
        if policy not in {"allow", "ask", "deny"}:
            raise ValueError("Policy must be allow, ask, or deny.")
        with self._lock:
            self._config["policies"][action] = policy
            self._write()
        self.audit.log(action, "policy_updated", permission=action, details={"policy": policy})
        return f"Policy for '{action}' set to '{policy}'."

    def register_approval_listener(self, listener: Callable[[ApprovalCard], None]) -> None:
        """Register a callback for real-time approval notifications (e.g. Telegram / HUD)."""
        with self._lock:
            if listener not in self._approval_listeners:
                self._approval_listeners.append(listener)

    def request_approval(
        self,
        action_type: str,
        title: str,
        description: str,
        details: dict[str, Any] | None = None,
        risk_level: str = "medium",
    ) -> ApprovalRequest:
        """Create and broadcast a human-in-the-loop ApprovalCard."""
        req_id = f"apr_{uuid.uuid4().hex[:10]}"
        card = ApprovalCard(
            request_id=req_id,
            action_type=action_type,
            title=title,
            description=description,
            risk_level=risk_level,
            details=details or {},
        )
        request = ApprovalRequest(card)
        with self._lock:
            self._approval_cards[req_id] = card
            self._approval_requests[req_id] = request
            self._pending[req_id] = card.to_dict()
            listeners = list(self._approval_listeners)

        self.audit.log(
            action_type,
            "approval_requested",
            permission=action_type,
            details={"request_id": req_id, "title": title, "risk": risk_level},
        )
        for listener in listeners:
            try:
                listener(card)
            except Exception as e:
                print(f"[PermissionManager] Error notifying approval listener: {e}")

        return request

    def resolve_approval(self, request_id: str, action: ApprovalAction | str, reason: str = "") -> bool:
        """Resolve an approval card with ALLOW_ONCE, ALWAYS_ALLOW, or REJECT."""
        with self._lock:
            request = self._approval_requests.get(request_id)
            if not request:
                return False
            self._pending.pop(request_id, None)

        if isinstance(action, str):
            normalized = action.lower().strip()
            if normalized in {"allow_once", "once", "allow"}:
                action_enum = ApprovalAction.ALLOW_ONCE
            elif normalized in {"always_allow", "always", "whitelist"}:
                action_enum = ApprovalAction.ALWAYS_ALLOW
            else:
                action_enum = ApprovalAction.REJECT
        else:
            action_enum = action

        decision = request.resolve(action_enum, reason=reason)

        if action_enum == ApprovalAction.ALWAYS_ALLOW:
            try:
                self.grant(request.card.action_type, persistent=True)
            except Exception:
                with self._lock:
                    if request.card.action_type not in self._config["session_grants"]:
                        self._config["session_grants"].append(request.card.action_type)
                        self._write()

        self.audit.log(
            request.card.action_type,
            f"approval_resolved_{action_enum.value}",
            permission=request.card.action_type,
            details={"request_id": request_id, "decision": decision, "reason": reason},
        )
        return decision

    def get_pending_approvals(self) -> list[dict[str, Any]]:
        with self._lock:
            return [card.to_dict() for card in self._approval_cards.values() if card.status == "pending"]

    def get_approval_card(self, request_id: str) -> ApprovalCard | None:
        with self._lock:
            return self._approval_cards.get(request_id)

    def describe(self) -> dict[str, Any]:
        with self._lock:
            return {
                "trusted_execution": self._config.get("trusted_execution", False),
                "autonomy_enabled": self._config.get("autonomy_enabled", False),
                "policies": dict(self._config["policies"]),
                "session_grants": list(self._config.get("session_grants", [])),
                "pending_requests": dict(self._pending),
                "pending_approval_cards": [c.to_dict() for c in self._approval_cards.values() if c.status == "pending"],
            }
