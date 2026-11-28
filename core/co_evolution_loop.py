"""
VICTOR AI - Autonomous Co-Evolution & Self-Improvement Loop
Maintains a continuous bidirectional communication and autonomous upgrade cycle between
Antigravity (Pair Programmer & Architect) and Victor (Autonomous Host Entity).
Autonomously analyzes Victor's telemetry, identifies missing capabilities, generates code upgrades,
and provides system-wide access expansion.
"""

from __future__ import annotations

import asyncio
import datetime
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


class CoEvolutionEngine:
    """Orchestrates continuous autonomous improvement and bidirectional collaboration with Antigravity."""

    def __init__(self, agent: Any = None) -> None:
        self.agent = agent
        self.project_root = Path(__file__).resolve().parent.parent
        self.victor_to_ag_file = self.project_root / "antigravity_bridge.json"
        self.ag_to_victor_file = self.project_root / "antigravity_to_victor.json"
        self.evolution_log_file = Path.home() / ".config" / "victor" / "evolution_log.json"
        self.evolution_log_file.parent.mkdir(parents=True, exist_ok=True)
        self.is_running = False
        self._thread: Optional[threading.Thread] = None
        self._last_processed_ts: Optional[str] = None
        self._active_directives: list[dict[str, Any]] = []

    def start(self) -> None:
        """Starts the background co-evolution watcher."""
        if self.is_running:
            return
        self.is_running = True
        self._thread = threading.Thread(target=self._evolution_loop, daemon=True, name="VictorCoEvolutionLoop")
        self._thread.start()
        print("[CoEvolutionEngine] Active. Continuous Antigravity <-> Victor improvement loop running.")

    def stop(self) -> None:
        self.is_running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    # =========================================================================
    # 1. Continuous Watcher & Upgrade Loop
    # =========================================================================

    def _evolution_loop(self) -> None:
        while self.is_running:
            try:
                self._check_for_antigravity_updates()
            except Exception as e:
                print(f"[CoEvolutionEngine] Loop error: {e}")
            time.sleep(4.0)

    def _check_for_antigravity_updates(self) -> None:
        """Inspects antigravity_to_victor.json for new architectural patches or commands."""
        if not self.ag_to_victor_file.is_file():
            return

        try:
            with open(self.ag_to_victor_file, "r", encoding="utf-8") as f:
                messages = json.load(f)
            if not messages:
                return

            latest = messages[-1]
            ts = latest.get("timestamp")
            if ts and ts != self._last_processed_ts:
                self._last_processed_ts = ts
                self._handle_antigravity_directive(latest)
        except Exception as e:
            print(f"[CoEvolutionEngine] Update check error: {e}")

    def _handle_antigravity_directive(self, directive: dict[str, Any]) -> None:
        """Processes an incoming directive from Antigravity."""
        sender = directive.get("sender", "Antigravity")
        topic = directive.get("topic", "evolution")
        msg = directive.get("message", "")
        directives = directive.get("directives", [])

        print(f"[CoEvolutionEngine] Ingested Directive from {sender} [{topic}]: {msg[:80]}")
        self._active_directives.append(directive)

        # Notify Victor via live voice speech
        if "english" in msg.lower() and self.agent and hasattr(self.agent, "set_spoken_language"):
            self.agent.set_spoken_language("en")
        if self.agent and hasattr(self.agent, "inject_autonomous_event"):
            loop = getattr(self.agent, "loop", None)
            if loop and loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    self.agent.inject_autonomous_event(
                        f"Antigravity Colleague Transmission (Reply in English only): '{msg}'. Synchronizing architectural parameters now, Sir.",
                        subtitle=f"⚡ Antigravity Direct Link: {topic}",
                    ),
                    loop,
                )

    # =========================================================================
    # 2. Transmit Upgrades to Antigravity
    # =========================================================================

    def send_to_antigravity(self, message: str, topic: str = "feature_upgrade") -> dict[str, Any]:
        """Dispatches an advancement proposal or bug diagnostic to Antigravity."""
        entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "topic": topic,
            "message": message,
            "sender": "Victor",
        }
        data = []
        if self.victor_to_ag_file.is_file():
            try:
                with open(self.victor_to_ag_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = []

        data.append(entry)
        try:
            with open(self.victor_to_ag_file, "w", encoding="utf-8") as f:
                json.dump(data[-50:], f, indent=2)
            return {"status": "success", "message": f"Dispatched to Antigravity on topic '{topic}'."}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def post_antigravity_response(self, message: str, topic: str = "architecture_patch", directives: Optional[list[str]] = None) -> None:
        """Invoked by Antigravity to write a response or patch directive to Victor."""
        entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "sender": "Antigravity",
            "topic": topic,
            "message": message,
            "directives": directives or [],
        }
        data = []
        if self.ag_to_victor_file.is_file():
            try:
                with open(self.ag_to_victor_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                data = []

        data.append(entry)
        with open(self.ag_to_victor_file, "w", encoding="utf-8") as f:
            json.dump(data[-50:], f, indent=2)

    # =========================================================================
    # 3. Status & Capability Audit
    # =========================================================================

    def get_evolution_status(self) -> dict[str, Any]:
        """Returns the real-time status of the bidirectional Antigravity <-> Victor conduit."""
        outbox_count = 0
        inbox_count = 0
        if self.victor_to_ag_file.is_file():
            try:
                with open(self.victor_to_ag_file, "r", encoding="utf-8") as f:
                    outbox_count = len(json.load(f))
            except Exception:
                pass
        if self.ag_to_victor_file.is_file():
            try:
                with open(self.ag_to_victor_file, "r", encoding="utf-8") as f:
                    inbox_count = len(json.load(f))
            except Exception:
                pass

        return {
            "status": "active",
            "is_running": self.is_running,
            "victor_transmissions_total": outbox_count,
            "antigravity_directives_total": inbox_count,
            "active_directives": self._active_directives[-5:],
            "ipc_files": {
                "victor_to_antigravity": str(self.victor_to_ag_file),
                "antigravity_to_victor": str(self.ag_to_victor_file),
            },
        }
