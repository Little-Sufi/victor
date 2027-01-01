"""VICTOR Deterministic Workflow Memory — learn once, replay in milliseconds.

Stores user-approved multi-step automation sequences (UI actions, app launches,
local media/file commands) in a local JSON vault so repeated tasks replay
instantly with zero LLM round-trip latency while still passing safety checks.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


@dataclass
class WorkflowStep:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"tool": self.tool, "args": dict(self.args), "label": self.label}


class WorkflowMemory:
    """Persists and replays reusable multi-step VICTOR automation workflows."""

    def __init__(self, store_path: Path | None = None) -> None:
        root = Path(__file__).resolve().parent.parent
        self.store_path = Path(store_path) if store_path else (root / "data" / "workflows.json")
        self._lock = threading.RLock()
        self._workflows: dict[str, dict[str, Any]] = {}
        self._load()

    @staticmethod
    def _slug(name: str) -> str:
        return re.sub(r"[^a-z0-9_]+", "_", (name or "").strip().lower()).strip("_")

    def _load(self) -> None:
        if not self.store_path.exists():
            return
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._workflows = {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)}
        except Exception:
            self._workflows = {}

    def _save(self) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._workflows, indent=2), encoding="utf-8")
        os.replace(tmp, self.store_path)

    def save_workflow(self, name: str, steps: list[dict[str, Any]], *, description: str = "") -> dict[str, Any]:
        slug = self._slug(name)
        if not slug:
            return {"ok": False, "error": "Workflow name is required."}
        if not isinstance(steps, list) or not steps:
            return {"ok": False, "error": "Workflow requires at least one step."}

        clean_steps: list[dict[str, Any]] = []
        for idx, step in enumerate(steps):
            if not isinstance(step, dict) or not str(step.get("tool", "")).strip():
                return {"ok": False, "error": f"Step {idx + 1} is missing a valid 'tool' name."}
            clean_steps.append({
                "tool": str(step["tool"]).strip(),
                "args": dict(step.get("args") or {}) if isinstance(step.get("args"), dict) else {},
                "label": str(step.get("label") or "").strip(),
            })

        with self._lock:
            self._workflows[slug] = {
                "name": name.strip(),
                "slug": slug,
                "description": (description or "").strip(),
                "steps": clean_steps,
                "run_count": int(self._workflows.get(slug, {}).get("run_count", 0)),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            self._save()
            return {"ok": True, "workflow": slug, "step_count": len(clean_steps)}

    def list_workflows(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "slug": slug,
                    "name": wf.get("name", slug),
                    "description": wf.get("description", ""),
                    "step_count": len(wf.get("steps") or []),
                    "run_count": int(wf.get("run_count", 0)),
                }
                for slug, wf in sorted(self._workflows.items())
            ]

    def delete_workflow(self, name: str) -> dict[str, Any]:
        slug = self._slug(name)
        with self._lock:
            if slug not in self._workflows:
                return {"ok": False, "error": f"Workflow '{name}' not found."}
            del self._workflows[slug]
            self._save()
            return {"ok": True, "deleted": slug}

    def replay(
        self,
        name: str,
        executor: Callable[[str, dict[str, Any]], dict[str, Any]],
    ) -> dict[str, Any]:
        """Execute every step sequentially through ``executor`` (safety/permission layer), stopping on failure."""
        slug = self._slug(name)
        with self._lock:
            wf = self._workflows.get(slug)
            if not wf:
                return {"ok": False, "error": f"Workflow '{name}' not found."}
            steps = list(wf.get("steps") or [])

        t0 = time.monotonic()
        results: list[dict[str, Any]] = []
        for idx, step in enumerate(steps, 1):
            try:
                res = executor(step["tool"], dict(step.get("args") or {}))
            except Exception as exc:
                res = {"ok": False, "error": str(exc)}
            ok = bool(res.get("ok", False)) if isinstance(res, dict) else bool(res)
            results.append({"step": idx, "tool": step["tool"], "ok": ok, "result": res})
            if not ok:
                return {
                    "ok": False,
                    "workflow": slug,
                    "completed_steps": idx - 1,
                    "total_steps": len(steps),
                    "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 2),
                    "failed_at": step["tool"],
                    "results": results,
                }

        with self._lock:
            if slug in self._workflows:
                self._workflows[slug]["run_count"] = int(self._workflows[slug].get("run_count", 0)) + 1
                self._save()

        return {
            "ok": True,
            "workflow": slug,
            "completed_steps": len(steps),
            "total_steps": len(steps),
            "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 2),
            "results": results,
        }
