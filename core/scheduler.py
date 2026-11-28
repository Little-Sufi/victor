"""Persistent in-process scheduling for approved VICTOR tools."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable


class ScheduledTaskManager:
    def __init__(self, path: str | None = None, executor: Callable[[str, dict[str, Any]], Any] | None = None) -> None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(project_root, "data", "scheduled_tasks.json")
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.executor = executor
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.tasks = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
            return value if isinstance(value, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _save(self) -> None:
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(self.tasks, handle, indent=2, ensure_ascii=False)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="victor-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None

    def add(self, name: str, tool_name: str, args: dict[str, Any], run_at: str, repeat_seconds: int = 0) -> str:
        try:
            due = datetime.fromisoformat(run_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("run_at must be an ISO-8601 datetime.") from exc
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        task = {
            "id": f"sched_{uuid.uuid4().hex[:12]}",
            "name": name.strip() or tool_name,
            "tool_name": tool_name.strip(),
            "args": args,
            "run_at": due.astimezone(timezone.utc).isoformat(),
            "repeat_seconds": max(0, int(repeat_seconds)),
            "status": "scheduled",
            "last_run": None,
            "last_result": None,
        }
        with self._lock:
            self.tasks.append(task)
            self._save()
        self.start()
        return task["id"]

    def cancel(self, task_id: str) -> bool:
        with self._lock:
            for task in self.tasks:
                if task["id"] == task_id:
                    task["status"] = "cancelled"
                    self._save()
                    return True
        return False

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(task) for task in self.tasks if task.get("status") != "cancelled"]

    def _run(self) -> None:
        while not self._stop.wait(1.0):
            now = datetime.now(timezone.utc)
            due_tasks: list[dict[str, Any]] = []
            with self._lock:
                for task in self.tasks:
                    if task.get("status") != "scheduled":
                        continue
                    try:
                        due = datetime.fromisoformat(task["run_at"].replace("Z", "+00:00"))
                    except (KeyError, ValueError):
                        task["status"] = "failed"
                        continue
                    if due <= now:
                        due_tasks.append(task)
            for task in due_tasks:
                self._execute(task)

    def _execute(self, task: dict[str, Any]) -> None:
        result: Any
        try:
            if not self.executor:
                raise RuntimeError("No scheduler executor is attached.")
            result = self.executor(task["tool_name"], task.get("args", {}))
            task["last_result"] = str(result)
            if task.get("repeat_seconds", 0) > 0:
                task["run_at"] = datetime.fromtimestamp(
                    time.time() + int(task["repeat_seconds"]), timezone.utc
                ).isoformat()
            else:
                task["status"] = "completed"
        except Exception as exc:  # pragma: no cover - background execution
            task["status"] = "failed"
            task["last_result"] = str(exc)
        task["last_run"] = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._save()
