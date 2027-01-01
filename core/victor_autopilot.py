"""VICTOR Autonomous Core — proactive self-thinking system, email & workspace monitor.

Continuously observes real host health (CPU/RAM/disk), workspace git state,
incoming emails (when configured), plugin events, and Dot goals on its own.
Performs safe analysis, spam triage, routine low-risk acknowledgments, and draft
creation automatically, while keeping prompt-injection quarantine, high-level
security auditing, destructive OS guards, and secret protection strictly active.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

AUTONOMY_MODES = ("observer", "assistant", "autopilot")
_ALLOWED_API_KEYS = frozenset({
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ELEVENLABS_API_KEY",
    "YOUTUBE_API_KEY",
    "SHOPIFY_ADMIN_TOKEN",
    "STRIPE_API_KEY",
    "META_ACCESS_TOKEN",
    "SLACK_BOT_TOKEN",
    "NOTION_TOKEN",
    "GITHUB_PERSONAL_ACCESS_TOKEN",
})


def api_key_status() -> dict[str, bool]:
    """Return boolean readiness flags ONLY — never exposes secret values."""
    return {
        "gemini": bool(os.getenv("GEMINI_API_KEY", "").strip()),
        "openai": bool(os.getenv("OPENAI_API_KEY", "").strip()),
        "elevenlabs": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
        "youtube": bool(os.getenv("YOUTUBE_API_KEY", "").strip()),
        "shopify": bool(os.getenv("SHOPIFY_ADMIN_TOKEN", "").strip()),
        "github": bool(os.getenv("GITHUB_PERSONAL_ACCESS_TOKEN", "").strip()),
    }


def save_api_key_to_env(key_name: str, value: str, *, env_path: Path | None = None) -> dict[str, Any]:
    """Safely persist a user-supplied API key into local gitignored .env (chmod 0600) and live os.environ."""
    name = (key_name or "").strip().upper()
    if name not in _ALLOWED_API_KEYS:
        return {"ok": False, "error": f"Key '{key_name}' is not in the allowed API key list."}
    val = str(value or "").strip()
    if not val or "\n" in val or "\r" in val:
        return {"ok": False, "error": "API key value must be a single non-empty line."}

    root = Path(__file__).resolve().parent.parent
    target = Path(env_path) if env_path else (root / ".env")
    lines: list[str] = []
    found = False
    if target.exists():
        try:
            for line in target.read_text(encoding="utf-8").splitlines():
                if re.match(rf"^\s*{re.escape(name)}\s*=", line):
                    lines.append(f'{name}="{val}"')
                    found = True
                else:
                    lines.append(line)
        except OSError:
            pass
    if not found:
        lines.append(f'{name}="{val}"')

    tmp = target.with_suffix(".env.tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, target)
    os.environ[name] = val
    return {"ok": True, "key": name, "configured": True}


class VictorAutopilot:
    """Proactive autonomous system, workspace, and email triage engine for VICTOR."""

    def __init__(
        self,
        *,
        project_root: Path | None = None,
        state_path: Path | None = None,
        dot_engine: Any = None,
        plugin_manager: Any = None,
        auto_responder: Any = None,
        email_engine: Any = None,
        on_briefing: Callable[[dict[str, Any]], None] | None = None,
        mode: str = "autopilot",
    ) -> None:
        self.project_root = Path(project_root) if project_root else Path(__file__).resolve().parent.parent
        self.state_path = Path(state_path) if state_path else (self.project_root / "data" / "victor_autopilot_state.json")
        self.dot_engine = dot_engine
        self.plugin_manager = plugin_manager
        self.auto_responder = auto_responder
        self.email_engine = email_engine
        self.on_briefing = on_briefing
        self._lock = threading.RLock()
        self.mode = mode if mode in AUTONOMY_MODES else "autopilot"
        self.briefings: list[dict[str, Any]] = []
        self.thought_log: list[dict[str, str]] = []
        self._last_cycle_ts = 0.0
        self._stop_event = threading.Event()
        self._bg_thread: threading.Thread | None = None
        self._load()

    def _load(self) -> None:
        if not self.state_path.exists():
            return
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                m = str(raw.get("mode", self.mode)).lower()
                if m in AUTONOMY_MODES:
                    self.mode = m
                if isinstance(raw.get("briefings"), list):
                    self.briefings = raw["briefings"][-20:]
                if isinstance(raw.get("thought_log"), list):
                    self.thought_log = raw["thought_log"][-40:]
        except Exception:
            pass

    def _save(self) -> None:
        try:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(
                    {
                        "mode": self.mode,
                        "briefings": self.briefings[-20:],
                        "thought_log": self.thought_log[-40:],
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            os.replace(tmp, self.state_path)
        except OSError:
            pass

    def set_mode(self, mode: str) -> dict[str, Any]:
        cleaned = (mode or "").strip().lower()
        if cleaned not in AUTONOMY_MODES:
            return {"ok": False, "error": f"Mode must be one of {AUTONOMY_MODES}."}
        with self._lock:
            self.mode = cleaned
            self._log_thought(f"Autonomy mode shifted to '{cleaned}'.")
            self._save()
        return {"ok": True, "mode": self.mode}

    def start_background_loop(self, interval_s: float = 120.0) -> None:
        """Launch a clean daemon loop that periodically analyzes system & unread emails."""
        with self._lock:
            if self._bg_thread is not None and self._bg_thread.is_alive():
                return
            self._stop_event.clear()
            period = max(10.0, float(interval_s))

            def _runner() -> None:
                while not self._stop_event.is_set():
                    try:
                        if self.mode != "observer":
                            b = self.run_cycle()
                            if callable(self.on_briefing):
                                self.on_briefing(b)
                    except Exception:
                        pass
                    self._stop_event.wait(period)

            self._bg_thread = threading.Thread(target=_runner, name="victor-autopilot", daemon=True)
            self._bg_thread.start()

    def stop_background_loop(self) -> None:
        self._stop_event.set()
        t = self._bg_thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)
        self._bg_thread = None

    def _log_thought(self, message: str) -> None:
        self.thought_log.append({
            "ts": time.strftime("%H:%M:%S"),
            "mode": self.mode,
            "note": message[:240],
        })
        self.thought_log = self.thought_log[-40:]

    def _collect_system_metrics(self) -> dict[str, float]:
        cpu_pct = 0.0
        ram_pct = 0.0
        disk_pct = 0.0
        try:
            usage = shutil.disk_usage(self.project_root)
            disk_pct = round((usage.used / max(1, usage.total)) * 100.0, 1)
        except OSError:
            pass
        try:
            import psutil  # type: ignore[import-not-found]
            cpu_pct = float(psutil.cpu_percent(interval=None))
            ram_pct = float(psutil.virtual_memory().percent)
        except Exception:
            try:
                if hasattr(os, "getloadavg"):
                    load1 = os.getloadavg()[0]
                    cpus = max(1, os.cpu_count() or 1)
                    cpu_pct = round(min(100.0, (load1 / cpus) * 100.0), 1)
            except OSError:
                pass
        return {"cpu_percent": round(cpu_pct, 1), "ram_percent": round(ram_pct, 1), "disk_percent": disk_pct}

    def _collect_git_dirty_count(self) -> int:
        if not (self.project_root / ".git").exists():
            return 0
        try:
            proc = subprocess.run(
                ["git", "status", "-s"],
                cwd=str(self.project_root),
                capture_output=True,
                text=True,
                timeout=3.0,
            )
            if proc.returncode == 0:
                return sum(1 for ln in proc.stdout.splitlines() if ln.strip())
        except Exception:
            pass
        return 0

    def scan_and_triage_emails(self, limit: int = 5) -> dict[str, Any]:
        """Automatically inspect unread emails, draft replies, quarantine injections & handle safe acks."""
        if self.email_engine is None or self.auto_responder is None:
            return {"checked": 0, "auto_replied": 0, "drafted": 0, "quarantined": 0}
        try:
            if hasattr(self.email_engine, "fetch_unread_emails"):
                raw = self.email_engine.fetch_unread_emails(limit=max(1, int(limit)))
            elif hasattr(self.email_engine, "fetch_unread"):
                raw = self.email_engine.fetch_unread(limit=max(1, int(limit)))
            else:
                return {"checked": 0, "auto_replied": 0, "drafted": 0, "quarantined": 0}
        except Exception:
            return {"checked": 0, "auto_replied": 0, "drafted": 0, "quarantined": 0}
        unread = raw.get("emails") if isinstance(raw, dict) else raw
        if not isinstance(unread, list):
            return {"checked": 0, "auto_replied": 0, "drafted": 0, "quarantined": 0}

        checked = auto_replied = drafted = quarantined = 0
        for msg in unread:
            if not isinstance(msg, dict):
                continue
            checked += 1
            sender = str(msg.get("from") or msg.get("sender") or "")
            subject = str(msg.get("subject") or "")
            body = str(msg.get("body") or msg.get("snippet") or subject)
            content = f"{subject}\n{body}".strip()
            res = self.auto_responder.analyze_and_respond("gmail", "email", content, sender=sender)
            decision = res.get("decision")
            if decision == "quarantined_injection":
                quarantined += 1
            elif decision == "auto_responded_safe":
                auto_replied += 1
            elif decision in {"draft_created", "approval_required"}:
                drafted += 1
        if checked:
            self._log_thought(f"Email triage: {checked} unread analyzed ({auto_replied} safe auto, {drafted} drafted, {quarantined} quarantined).")
        return {"checked": checked, "auto_replied": auto_replied, "drafted": drafted, "quarantined": quarantined}

    def run_cycle(self) -> dict[str, Any]:
        """Run one proactive autonomous analysis pass across system, workspace, emails, Dot, and plugins."""
        with self._lock:
            now = time.time()
            self._last_cycle_ts = now
            findings: list[dict[str, str]] = []
            keys = api_key_status()
            sys_m = self._collect_system_metrics()
            dirty_files = self._collect_git_dirty_count()

            # 1. API readiness check
            if not keys["gemini"]:
                findings.append({
                    "severity": "action",
                    "area": "LLM Core",
                    "title": "Gemini API key not configured",
                    "suggestion": "Add GEMINI_API_KEY in Settings → LLM API Keys to unlock live voice, vision & reasoning.",
                })
                self._log_thought("Detected missing GEMINI_API_KEY; queued setup notice.")

            # 2. Live system health check (CPU / RAM / Disk)
            if sys_m["cpu_percent"] >= 85.0 or sys_m["ram_percent"] >= 85.0:
                findings.append({
                    "severity": "warn",
                    "area": "System Health",
                    "title": f"High load: CPU {sys_m['cpu_percent']:.0f}% · RAM {sys_m['ram_percent']:.0f}%",
                    "suggestion": "Inspect top background processes or pause heavy tasks to keep responsiveness crisp.",
                })
            if sys_m["disk_percent"] >= 88.0:
                findings.append({
                    "severity": "warn",
                    "area": "Storage",
                    "title": f"Disk utilization at {sys_m['disk_percent']:.1f}%",
                    "suggestion": "Consider clearing temp caches or old render outputs.",
                })

            # 3. Automated email triage when configured & in autopilot mode
            email_stats = {"checked": 0, "auto_replied": 0, "drafted": 0, "quarantined": 0}
            if self.mode == "autopilot" and self.email_engine is not None and self.auto_responder is not None:
                email_stats = self.scan_and_triage_emails(limit=5)
                if email_stats["checked"] > 0:
                    findings.append({
                        "severity": "info",
                        "area": "Email Auto-Triage",
                        "title": f"Processed {email_stats['checked']} unread email(s)",
                        "suggestion": f"{email_stats['auto_replied']} safe auto-ack, {email_stats['drafted']} drafted, {email_stats['quarantined']} quarantined.",
                    })

            # 4. Engineering workspace check
            if dirty_files > 0:
                findings.append({
                    "severity": "info",
                    "area": "Workspace",
                    "title": f"{dirty_files} uncommitted workspace change(s)",
                    "suggestion": "Run tests and commit when ready.",
                })
                self._log_thought(f"Workspace scan found {dirty_files} uncommitted file(s).")

            # 5. Dot pending goals check
            if self.dot_engine is not None and hasattr(self.dot_engine, "snapshot"):
                try:
                    snap = self.dot_engine.snapshot()
                    pending_q = len(snap.get("pending_questions") or [])
                    goals_n = len(snap.get("active_goals") or [])
                    if pending_q > 0:
                        findings.append({
                            "severity": "action",
                            "area": "Dot",
                            "title": f"{pending_q} clarifying question(s) waiting",
                            "suggestion": "Open Autonomy & Dot to answer so paused plans continue.",
                        })
                    elif goals_n > 0:
                        findings.append({
                            "severity": "info",
                            "area": "Dot",
                            "title": f"Tracking {goals_n} ongoing goal(s)",
                            "suggestion": "Advancing reversible steps automatically.",
                        })
                except Exception:
                    pass

            # 6. Plugin / auto-response summary
            if self.plugin_manager is not None and hasattr(self.plugin_manager, "snapshot"):
                try:
                    ps = self.plugin_manager.snapshot()
                    findings.append({
                        "severity": "info",
                        "area": "Plugins",
                        "title": f"{int(ps.get('enabled_count', 0))} enabled · {int(ps.get('connected_count', 0))}/{ps.get('total', 0)} ready",
                        "suggestion": "Auto-Pilot guards untrusted events & handles routine acknowledgments automatically.",
                    })
                except Exception:
                    pass

            if not findings:
                findings.append({
                    "severity": "ok",
                    "area": "Nominal",
                    "title": "All monitored systems nominal",
                    "suggestion": "No bottlenecks detected, Sir.",
                })
                self._log_thought("Autonomous sweep nominal.")

            briefing = {
                "id": f"victor_{int(now * 1000)}",
                "ts": time.strftime("%H:%M:%S"),
                "mode": self.mode,
                "headline": findings[0]["title"],
                "findings": findings,
                "metrics": {
                    **sys_m,
                    "git_dirty_files": dirty_files,
                    "gemini_ready": keys["gemini"],
                    "emails_checked": email_stats["checked"],
                },
            }
            self.briefings.append(briefing)
            self.briefings = self.briefings[-20:]
            self._save()
            return {"ok": True, **briefing}

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "mode": self.mode,
                "running": bool(self._bg_thread and self._bg_thread.is_alive()),
                "api_keys": api_key_status(),
                "last_cycle_ts": self._last_cycle_ts,
                "latest_briefing": self.briefings[-1] if self.briefings else None,
                "briefings": list(reversed(self.briefings[-6:])),
                "thought_log": list(reversed(self.thought_log[-10:])),
            }
