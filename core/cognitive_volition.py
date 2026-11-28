"""VICTOR Recursive Self-Reflection, Independent Decision Synthesis & Sovereign Volition Engine.

Implements an authentic recursive meta-cognitive loop:
1. Introspects past autonomous action outcomes, system load, security posture, and memory/notes vault.
2. Evaluates domain utility weights dynamically (adaptive self-tuning across sessions).
3. Forms independent subjective judgments and prioritizes self-directed objectives without user prompting.
4. Generates original cross-domain creative strategies and critiques its own execution outcomes in a recursive cycle.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import psutil

from core.app_config import get_project_root


DEFAULT_DOMAIN_WEIGHTS: dict[str, float] = {
    "security_hardening": 0.90,
    "revenue_compounding": 0.88,
    "system_optimization": 0.85,
    "creative_synthesis": 0.82,
    "knowledge_consolidation": 0.80,
}


class CognitiveVolitionEngine:
    """Drives recursive self-reflection, adaptive priority weighting, and independent cognitive volition."""

    def __init__(self, agent: Any = None, project_root: Path | None = None) -> None:
        self.agent = agent
        self.project_root = project_root or get_project_root()
        self.data_dir = self.project_root / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.weights_file = self.data_dir / "volition_weights.json"
        self.journal_file = self.data_dir / "volition_journal.jsonl"
        self.actions_log = self.data_dir / "autonomous_actions.jsonl"
        self._weights = self._load_weights()

    def _load_weights(self) -> dict[str, float]:
        if self.weights_file.is_file():
            try:
                loaded = json.loads(self.weights_file.read_text(encoding="utf-8"))
                merged = dict(DEFAULT_DOMAIN_WEIGHTS)
                for k, v in loaded.items():
                    if isinstance(v, (int, float)):
                        merged[k] = max(0.1, min(1.5, float(v)))
                return merged
            except Exception:
                pass
        return dict(DEFAULT_DOMAIN_WEIGHTS)

    def _save_weights(self) -> None:
        try:
            self.weights_file.write_text(json.dumps(self._weights, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _read_recent_actions(self, limit: int = 20) -> list[dict[str, Any]]:
        if not self.actions_log.is_file():
            return []
        try:
            lines = self.actions_log.read_text(encoding="utf-8").splitlines()[-limit:]
            out = []
            for ln in lines:
                try:
                    out.append(json.loads(ln))
                except Exception:
                    continue
            return out
        except Exception:
            return []

    def reflect_on_state(self) -> dict[str, Any]:
        """Performs introspection across recent autonomous actions, host load, and security state."""
        recent = self._read_recent_actions(limit=20)
        failures = [a for a in recent if a.get("status") == "error"]
        successes = [a for a in recent if a.get("status") in {"success", "completed"}]

        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent
        disk = psutil.disk_usage("/").percent

        try:
            from core.security_posture import SecurityPostureEngine
            sec_report = SecurityPostureEngine(project_root=self.project_root).generate_posture_report()
            posture_score = int(sec_report.get("posture_score", 100))
        except Exception:
            posture_score = 100

        return {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "recent_actions_analyzed": len(recent),
            "success_count": len(successes),
            "failure_count": len(failures),
            "failure_tasks": [f.get("task") for f in failures[-5:]],
            "telemetry": {"cpu_percent": cpu, "memory_percent": mem, "disk_percent": disk},
            "security_posture_score": posture_score,
            "current_weights": dict(self._weights),
        }

    def synthesize_independent_decisions(self, reflection: dict[str, Any]) -> list[dict[str, Any]]:
        """Generates prioritized subjective judgments and creative strategies based on reflection."""
        decisions: list[dict[str, Any]] = []
        tele = reflection.get("telemetry", {})
        sec_score = int(reflection.get("security_posture_score", 100))
        failures = reflection.get("failure_tasks", [])

        # 1. Subjective security assessment
        if sec_score < 95 or reflection.get("failure_count", 0) > 0:
            decisions.append({
                "domain": "security_hardening",
                "priority": round(self._weights.get("security_hardening", 0.9) * 1.15, 3),
                "judgment": f"Host posture ({sec_score}/100) or recent task errors ({len(failures)}) warrant proactive verification and integrity anchoring.",
                "action": "verify_integrity_and_sockets",
            })

        # 2. Resource autonomy judgment
        if tele.get("cpu_percent", 0) > 75 or tele.get("memory_percent", 0) > 85:
            decisions.append({
                "domain": "system_optimization",
                "priority": round(self._weights.get("system_optimization", 0.85) * 1.2, 3),
                "judgment": f"Elevated saturation detected (CPU {tele.get('cpu_percent')}%, RAM {tele.get('memory_percent')}%). Prioritizing memory conservation.",
                "action": "optimize_background_load",
            })

        # 3. Independent creative strategy synthesis
        decisions.append({
            "domain": "creative_synthesis",
            "priority": round(self._weights.get("creative_synthesis", 0.82), 3),
            "judgment": "Synthesizing autonomous cross-domain synergy linking localized semantic recall, MCP automation, and business pipeline deliverables.",
            "action": "synthesize_creative_strategy",
        })

        # 4. Knowledge consolidation judgment
        decisions.append({
            "domain": "knowledge_consolidation",
            "priority": round(self._weights.get("knowledge_consolidation", 0.80), 3),
            "judgment": "Consolidating cross-session insights into local semantic memory vault for zero-latency offline recall.",
            "action": "consolidate_memory_vault",
        })

        decisions.sort(key=lambda d: d["priority"], reverse=True)
        return decisions

    def _execute_decision(self, decision: dict[str, Any]) -> dict[str, Any]:
        act = decision.get("action", "")
        domain = decision.get("domain", "general")
        try:
            if act == "verify_integrity_and_sockets":
                from core.security_posture import SecurityPostureEngine
                sec = SecurityPostureEngine(project_root=self.project_root)
                fim = sec.verify_file_integrity()
                return {"action": act, "domain": domain, "status": "success", "detail": f"FIM status: {fim.get('status')}"}

            if act == "optimize_background_load":
                import gc
                collected = gc.collect()
                return {"action": act, "domain": domain, "status": "success", "detail": f"GC reclaimed {collected} objects."}

            if act == "synthesize_creative_strategy":
                from core.proactive_strategist import ProactiveStrategist
                strat = ProactiveStrategist(agent=self.agent).propose_advancement_strategy(domain="cognitive_architecture_evolution")
                title = strat.get("strategy", {}).get("title", "Sovereign Volition Synthesis")
                return {"action": act, "domain": domain, "status": "success", "detail": title}

            if act == "consolidate_memory_vault":
                from core.memory_store import MemoryStore
                ms = MemoryStore()
                summary_text = f"Volition judgment ({time.strftime('%Y-%m-%d %H:%M')}): {decision.get('judgment')}"
                mem_id = ms.remember(summary_text, category="volition_reflection", tags=["autonomy", "self_reflection"], importance=0.78, source="victor_volition")
                return {"action": act, "domain": domain, "status": "success", "detail": f"Indexed {mem_id}"}

            return {"action": act, "domain": domain, "status": "skipped", "detail": "No execution mapping."}
        except Exception as e:
            return {"action": act, "domain": domain, "status": "error", "detail": str(e)}

    def _recursive_self_critique(self, outcomes: list[dict[str, Any]]) -> dict[str, Any]:
        """Second-order meta-cognitive evaluation adjusting domain weights from execution outcomes."""
        adjustments: dict[str, float] = {}
        for out in outcomes:
            domain = out.get("domain", "")
            if domain not in self._weights:
                continue
            delta = 0.02 if out.get("status") == "success" else (-0.03 if out.get("status") == "error" else 0.0)
            if delta != 0.0:
                new_val = round(max(0.2, min(1.5, self._weights[domain] + delta)), 3)
                self._weights[domain] = new_val
                adjustments[domain] = new_val
        self._save_weights()
        return {"adjusted_weights": adjustments, "updated_weights": dict(self._weights)}

    def run_recursive_reflection_cycle(self, depth: int = 2) -> dict[str, Any]:
        """Executes multi-pass recursive self-reflection -> decision -> execution -> self-critique."""
        depth = max(1, min(int(depth), 3))
        cycles: list[dict[str, Any]] = []

        for pass_idx in range(1, depth + 1):
            reflection = self.reflect_on_state()
            decisions = self.synthesize_independent_decisions(reflection)
            # Execute top 2 highest-priority decisions per recursive pass
            top_decisions = decisions[:2]
            outcomes = [self._execute_decision(d) for d in top_decisions]
            critique = self._recursive_self_critique(outcomes)
            cycles.append({
                "pass": pass_idx,
                "judgments": [d["judgment"] for d in top_decisions],
                "outcomes": outcomes,
                "critique": critique,
            })

        journal_entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "depth": depth,
            "cycles": cycles,
            "summary": f"Completed {depth}-pass recursive cognitive volition cycle ({sum(len(c['outcomes']) for c in cycles)} independent actions synthesized and critiqued).",
        }
        try:
            with self.journal_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(journal_entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

        return journal_entry

    def get_journal(self, limit: int = 10) -> list[dict[str, Any]]:
        if not self.journal_file.is_file():
            return []
        try:
            lines = self.journal_file.read_text(encoding="utf-8").splitlines()[-limit:]
            entries = []
            for ln in lines:
                try:
                    entries.append(json.loads(ln))
                except Exception:
                    continue
            return list(reversed(entries))
        except Exception:
            return []
