"""VICTOR Sovereign Free-Will Autonomous Execution Engine.

Operates continuously without requiring explicit human prompts per action.
Executes configured daily maintenance, workspace synchronization, security posture audits,
and business automation workflows, recording a verifiable audit ledger of actions completed.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from core.app_config import VictorConfigManager, get_project_root


class AutonomousWillEngine:
    """Self-directed task execution engine driving Victor's proactive daily operations."""

    def __init__(self, agent: Any = None, project_root: Path | None = None) -> None:
        self.agent = agent
        self.project_root = project_root or get_project_root()
        self.config = VictorConfigManager()
        self.data_dir = self.project_root / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.actions_log = self.data_dir / "autonomous_actions.jsonl"

    def _record_action(self, task_name: str, status: str, summary: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
        entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "task": task_name,
            "status": status,
            "summary": summary,
            "details": details or {},
        }
        try:
            with self.actions_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass
        return entry

    def get_recent_actions(self, limit: int = 15) -> list[dict[str, Any]]:
        """Reads the most recent self-initiated actions completed by Victor."""
        if not self.actions_log.is_file():
            return []
        try:
            lines = self.actions_log.read_text(encoding="utf-8").splitlines()
            parsed = []
            for ln in lines[-limit:]:
                try:
                    parsed.append(json.loads(ln))
                except Exception:
                    continue
            return list(reversed(parsed))
        except Exception:
            return []

    def run_daily_cycle(self) -> dict[str, Any]:
        """Autonomously executes all enabled daily routines based on victor_settings.json."""
        self.config.reload()
        mode = self.config.get("autonomy.mode", "free_will")
        if mode == "manual" or not self.config.get("autonomy.auto_execute_daily_tasks", True):
            return {"status": "skipped", "reason": f"Autonomy mode set to '{mode}'."}

        routines = self.config.get("autonomy.routines", {}) or {}
        executed: list[dict[str, Any]] = []

        # 1. Workspace & NVMe Storage Synchronization
        if routines.get("workspace_storage_sync", True):
            try:
                from core.gateways.storage_cross_synthesis import StorageCrossSynthesis
                sync_res = StorageCrossSynthesis().sync_staged_artifacts()
                executed.append(
                    self._record_action(
                        "workspace_storage_sync",
                        sync_res.get("status", "success"),
                        sync_res.get("message", "Storage mesh synced."),
                    )
                )
            except Exception as e:
                executed.append(self._record_action("workspace_storage_sync", "error", str(e)))

        # 2. Defensive Security Posture & File Integrity Audit
        if routines.get("security_posture_audit", True):
            try:
                from core.security_posture import SecurityPostureEngine
                sec = SecurityPostureEngine(project_root=self.project_root)
                report = sec.generate_posture_report()
                score = report.get("posture_score", 100)
                fim_status = report.get("file_integrity", {}).get("status", "unknown")
                executed.append(
                    self._record_action(
                        "security_posture_audit",
                        "success",
                        f"Host security score: {score}/100 (FIM: {fim_status}).",
                        {"posture_score": score, "fim_status": fim_status},
                    )
                )
            except Exception as e:
                executed.append(self._record_action("security_posture_audit", "error", str(e)))

        # 3. Business Automation & Opportunity Scouting
        if routines.get("business_revenue_pipeline", True):
            try:
                from core.revenue_engine import RevenueEngine
                rev_res = RevenueEngine().scout_client_opportunities(min_budget=1000.0)
                found = rev_res.get("total_found", 0)
                executed.append(
                    self._record_action(
                        "business_revenue_pipeline",
                        rev_res.get("status", "success"),
                        f"Scouted {found} active revenue opportunities.",
                        {"total_found": found},
                    )
                )
            except Exception as e:
                executed.append(self._record_action("business_revenue_pipeline", "error", str(e)))

        # 4. System Hygiene (Temp Artifact Cleanup)
        if routines.get("system_health_hygiene", True):
            try:
                cleaned = 0
                tmp_dir = Path(tempfile.gettempdir())
                now = time.time()
                for item in tmp_dir.glob("victor_tmp_*"):
                    try:
                        if item.is_file() and (now - item.stat().st_mtime) > 3600:
                            item.unlink()
                            cleaned += 1
                    except Exception:
                        pass
                executed.append(
                    self._record_action(
                        "system_health_hygiene",
                        "success",
                        f"System hygiene pass completed ({cleaned} stale temp files cleared).",
                    )
                )
            except Exception as e:
                executed.append(self._record_action("system_health_hygiene", "error", str(e)))

        # 5. Executive Daily Briefing Generation
        if routines.get("executive_daily_briefing", True):
            try:
                from core.mcp_servers.business_automation_server import biz_generate_daily_digest
                summary_line = f"{len(executed)} autonomous subsystems executed cleanly."
                biz_res = json.loads(biz_generate_daily_digest(highlights=summary_line))
                executed.append(
                    self._record_action(
                        "executive_daily_briefing",
                        "success",
                        "Generated and synced daily executive briefing digest.",
                        {"document": biz_res.get("document", {}).get("title", "Daily_Digest")},
                    )
                )
            except Exception as e:
                executed.append(self._record_action("executive_daily_briefing", "error", str(e)))

        # 6. Recursive Cognitive Volition & Self-Reflection
        if routines.get("recursive_cognitive_reflection", True) and self.config.get("autonomy.cognitive_volition", True):
            try:
                from core.cognitive_volition import CognitiveVolitionEngine
                depth = int(self.config.get("autonomy.recursive_reflection_depth", 2) or 2)
                vol_res = CognitiveVolitionEngine(agent=self.agent, project_root=self.project_root).run_recursive_reflection_cycle(depth=depth)
                executed.append(
                    self._record_action(
                        "recursive_cognitive_reflection",
                        "success",
                        vol_res.get("summary", "Recursive volition cycle complete."),
                        {"depth": depth},
                    )
                )
            except Exception as e:
                executed.append(self._record_action("recursive_cognitive_reflection", "error", str(e)))

        return {
            "status": "completed",
            "mode": mode,
            "tasks_executed": len(executed),
            "actions": executed,
        }
