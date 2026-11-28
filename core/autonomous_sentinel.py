"""Autonomous Sentinel & 24/7 Continuous Background Supervisor for VICTOR.

Continuously monitors:
1. Live Email Inbox: intercepts incoming emails and alerts both Desktop voice and Mobile Telegram.
2. Mobile Interactive Admin Node: 2-way approval & command gateway to the user's phone.
3. System Health & Resource Sentinel: CPU/RAM saturation, low storage, background task completion.
4. Revenue Pipelines: automated scheduled execution of video rendering, ad rebalancing, and client scouting.
"""

from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import psutil


class AutonomousSentinel:
    """Supervises Victor's autonomous background loops and cross-device communication."""

    def __init__(
        self,
        agent: Any = None,
        email_engine: Any = None,
        whatsapp_engine: Any = None,
        instagram_engine: Any = None,
        telegram_gateway: Any = None,
    ) -> None:
        self.agent = agent
        self.email_engine = email_engine
        self.whatsapp_engine = whatsapp_engine
        self.instagram_engine = instagram_engine
        self.telegram_gateway = telegram_gateway

        self.is_running = False
        self._sentinel_thread: threading.Thread | None = None
        self._seen_email_ids: set[str] = set()
        self._last_health_check = 0.0
        self._last_email_check = 0.0
        self._last_revenue_check = 0.0
        self._last_strategy_check = 0.0
        self._last_will_cycle = 0.0

        try:
            from core.proactive_strategist import ProactiveStrategist
            self.strategist = ProactiveStrategist(agent=self.agent)
        except Exception as e:
            print(f"[AutonomousSentinel] Warning initializing ProactiveStrategist: {e}")
            self.strategist = None

        try:
            from core.autonomous_will import AutonomousWillEngine
            self.will_engine = AutonomousWillEngine(agent=self.agent)
        except Exception as e:
            print(f"[AutonomousSentinel] Warning initializing AutonomousWillEngine: {e}")
            self.will_engine = None

        # Wire callbacks if engines are provided
        if self.email_engine and hasattr(self.email_engine, "on_new_email"):
            self.email_engine.on_new_email = self.on_new_email_detected

    def start(self) -> None:
        """Launches the continuous sentinel in a dedicated daemon thread."""
        if self.is_running:
            return
        self.is_running = True
        self._sentinel_thread = threading.Thread(target=self._supervision_loop, daemon=True, name="VictorSentinel")
        self._sentinel_thread.start()
        print("[AutonomousSentinel] Active. Continuous 24/7 system, inbox & phone sentinel deployed.")

    def stop(self) -> None:
        """Stops the continuous sentinel loop."""
        self.is_running = False

    def _supervision_loop(self) -> None:
        """Continuous background loop executing multi-stream monitoring."""
        while self.is_running:
            try:
                now = time.monotonic()

                # 1. Email Inbox Monitoring (Every 35 seconds)
                if now - self._last_email_check > 35.0:
                    self._last_email_check = now
                    self._check_live_email()

                # 2. Hardware Resource & Saturation Sentinel (Every 60 seconds)
                if now - self._last_health_check > 60.0:
                    self._last_health_check = now
                    self._check_system_health()

                # 3. Scheduled Revenue Pipeline Audits (Every 300 seconds / 5 mins)
                if now - self._last_revenue_check > 300.0:
                    self._last_revenue_check = now
                    self._audit_revenue_streams()

                # 4. Proactive Strategy Synthesis & Ideological Advancement (Every 180 seconds)
                if now - self._last_strategy_check > 180.0:
                    self._last_strategy_check = now
                    self._run_proactive_strategy_analysis()

                # 5. Free-Will Autonomous Execution Cycle (configurable heartbeat)
                if self.will_engine:
                    hb = float(self.will_engine.config.get("autonomy.heartbeat_seconds", 120) or 120)
                    if now - self._last_will_cycle > hb:
                        self._last_will_cycle = now
                        self._run_free_will_cycle()

            except Exception as e:
                print(f"[AutonomousSentinel] Loop exception: {e}")

            time.sleep(5.0)

    # =========================================================================
    # 1. Live Email Interception
    # =========================================================================

    def _check_live_email(self) -> None:
        if not self.email_engine or not hasattr(self.email_engine, "fetch_unread_emails"):
            return
        if not self.email_engine.is_configured():
            return

        try:
            res = self.email_engine.fetch_unread_emails(limit=3, mark_read=False)
            if res.get("status") == "success":
                for em in res.get("emails", []):
                    eid = em.get("id")
                    if eid and eid not in self._seen_email_ids:
                        self._seen_email_ids.add(eid)
                        self.on_new_email_detected(em)
        except Exception as e:
            print(f"[AutonomousSentinel] Email poll error: {e}")

    def on_new_email_detected(self, email_item: dict[str, Any]) -> None:
        """Triggered immediately when a new email reaches the inbox."""
        sender = email_item.get("sender", "Unknown")
        subject = email_item.get("subject", "(No Subject)")
        snippet = email_item.get("snippet", "")

        briefing = f"Sir, you have a new incoming email from {sender}. Subject: '{subject}'."
        print(f"[AutonomousSentinel] New Email Alert: {sender} — {subject}")

        # Proactively inject event into Gemini Live session (Victor speaks out loud)
        if self.agent and hasattr(self.agent, "inject_autonomous_event"):
            loop = getattr(self.agent, "loop", None)
            if loop and loop.is_running():
                coro = self.agent.inject_autonomous_event(
                    f"Autonomous Sentinel Alert: New email received from {sender}. Subject: '{subject}'. Snippet: '{snippet[:120]}'. Brief Sir now with poise.",
                    subtitle=f"✉️ New Email: {sender} — {subject}",
                )
                if asyncio.iscoroutine(coro):
                    asyncio.run_coroutine_threadsafe(coro, loop)

        # Proactively dispatch push notification to user's mobile phone via Telegram
        if self.telegram_gateway and getattr(self.telegram_gateway, "token", ""):
            msg = (
                f"✉️ *New Email Received*\n\n"
                f"*From:* `{sender}`\n"
                f"*Subject:* `{subject}`\n"
                f"*Snippet:* _{snippet[:200]}_\n\n"
                f"_Reply to Victor or use desktop HUD to draft response._"
            )
            self._send_mobile_push(msg)

    # =========================================================================
    # 2. System Hardware Sentinel
    # =========================================================================

    def _check_system_health(self) -> None:
        try:
            cpu = psutil.cpu_percent(interval=None)
            mem = psutil.virtual_memory().percent
            disk = psutil.disk_usage("/").percent

            if cpu > 92.0:
                alert = f"Host CPU saturation warning: load is at {cpu:.1f}%."
                self._dispatch_critical_alert("CPU Spike", alert)
            elif mem > 94.0:
                alert = f"System RAM critically low: memory utilization is at {mem:.1f}%."
                self._dispatch_critical_alert("Memory Warning", alert)
            elif disk > 95.0:
                alert = f"Root disk partition nearly full: {disk:.1f}% capacity used."
                self._dispatch_critical_alert("Storage Full", alert)
        except Exception:
            pass

    def _dispatch_critical_alert(self, title: str, message: str) -> None:
        print(f"[AutonomousSentinel] {title}: {message}")
        if self.telegram_gateway and getattr(self.telegram_gateway, "token", ""):
            self._send_mobile_push(f"⚠️ *System Sentinel Alert*\n\n*{title}*: {message}")

    # =========================================================================
    # 3. Revenue Stream Sentinel
    # =========================================================================

    def _audit_revenue_streams(self) -> None:
        revenue_engine = getattr(self.agent, "revenue_engine", None)
        if not revenue_engine:
            return
        # Background opportunity check without stalling UI
        try:
            res = revenue_engine.scout_client_opportunities(min_budget=1000.0)
            found = res.get("total_found", 0)
            if found > 0:
                print(f"[AutonomousSentinel] Revenue Scout found {found} high-ticket opportunities.")
        except Exception:
            pass

    # =========================================================================
    # 4. Proactive Ideological Synthesis Sentinel
    # =========================================================================

    def _run_proactive_strategy_analysis(self) -> None:
        """Autonomously synthesizes advancement concepts and proactive workflows."""
        if not self.strategist:
            return
        try:
            res = self.strategist.run_continuous_background_analysis()
            if res and res.get("status") == "success":
                strat = res.get("strategy", {})
                title = strat.get("title", "Autonomous Strategy")
                thesis = strat.get("thesis", "")
                print(f"[AutonomousSentinel] Proactive Strategy Synthesized: {title}")

                # Notify via Live speech if agent connected
                if self.agent and hasattr(self.agent, "inject_autonomous_event"):
                    loop = getattr(self.agent, "loop", None)
                    if loop and loop.is_running():
                        coro = self.agent.inject_autonomous_event(
                            f"Autonomous Strategic Action: I formulated '{title}' ({thesis}) and initiated execution across the active pipeline.",
                            subtitle=f"💡 Autonomous Action: {title}",
                        )
                        if asyncio.iscoroutine(coro):
                            asyncio.run_coroutine_threadsafe(coro, loop)

                # Push to mobile phone
                if self.telegram_gateway and getattr(self.telegram_gateway, "token", ""):
                    vectors_str = "\n".join([f"• {v}" for v in strat.get("advancement_vectors", [])[:3]])
                    msg = (
                        f"💡 *Autonomous Strategy Executed*\n\n"
                        f"*{title}*\n"
                        f"_Model: {strat.get('ideological_model', 'Autonomous')}_\n\n"
                        f"*Thesis:* {thesis}\n\n"
                        f"*Advancement Vectors:*\n{vectors_str}"
                    )
                    self._send_mobile_push(msg)
        except Exception as e:
            print(f"[AutonomousSentinel] Proactive strategy error: {e}")

    def _run_free_will_cycle(self) -> None:
        """Executes self-directed daily routines autonomously without waiting for prompts."""
        if not self.will_engine:
            return
        try:
            res = self.will_engine.run_daily_cycle()
            count = res.get("tasks_executed", 0)
            if count > 0:
                print(f"[AutonomousWill] Completed {count} self-directed operational tasks cleanly.")
        except Exception as e:
            print(f"[AutonomousWill] Cycle error: {e}")

    # =========================================================================
    # 5. Mobile Phone Gateway Helper
    # =========================================================================

    def _send_mobile_push(self, text: str) -> None:
        """Sends instant push message to user's phone via Telegram."""
        if not self.telegram_gateway:
            return
        loop = getattr(self.telegram_gateway, "_loop", None)
        if loop and loop.is_running():
            asyncio.run_coroutine_threadsafe(self.telegram_gateway.send_notification(text), loop)
        else:
            # Sync fallback
            try:
                import urllib.parse, urllib.request
                token = self.telegram_gateway.token
                chats = self.telegram_gateway.allowed_chat_ids
                for cid in chats:
                    url = f"https://api.telegram.org/bot{token}/sendMessage"
                    data = urllib.parse.urlencode({"chat_id": cid, "text": text, "parse_mode": "Markdown"}).encode("utf-8")
                    req = urllib.request.Request(url, data=data, method="POST")
                    with urllib.request.urlopen(req, timeout=8):
                        pass
            except Exception as e:
                print(f"[AutonomousSentinel] Mobile push failed: {e}")
