"""ChatGPT Dot-inspired proactive continuity, goal tracking, and clarifying-question engine.

Keeps ongoing goals and open questions across sessions, asks crisp clarifying
questions whenever intent is genuinely ambiguous, and queues safe read-only
follow-up checks while routing any high-impact actions through PermissionManager.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
from typing import Any, Callable


class DotProactiveEngine:
    """Persistent personal continuity loop (goals, clarifying questions, safe background ticks)."""

    def __init__(
        self,
        path: str | None = None,
        *,
        on_question: Callable[[dict[str, Any]], None] | None = None,
        on_goal_update: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(root, "data", "dot_state.json")
        self._lock = threading.RLock()
        self.on_question = on_question
        self.on_goal_update = on_goal_update
        self._state = self._load()

    def _default_state(self) -> dict[str, Any]:
        return {
            "goals": [],
            "questions": [],
            "custom_instructions": "",
            "last_tick_at": 0.0,
        }

    def _load(self) -> dict[str, Any]:
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as handle:
                    raw = json.load(handle)
                if isinstance(raw, dict):
                    base = self._default_state()
                    base["goals"] = list(raw.get("goals", []))
                    base["questions"] = list(raw.get("questions", []))
                    base["custom_instructions"] = str(raw.get("custom_instructions", ""))
                    base["last_tick_at"] = float(raw.get("last_tick_at", 0.0))
                    return base
            except (OSError, ValueError, json.JSONDecodeError):
                pass
        return self._default_state()

    def _save(self) -> None:
        parent = os.path.dirname(self.path) or "."
        try:
            os.makedirs(parent, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".dot_", suffix=".tmp", dir=parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(self._state, handle, indent=2, ensure_ascii=False)
                if os.name != "nt":
                    try:
                        os.chmod(tmp, 0o600)
                    except OSError:
                        pass
                os.replace(tmp, self.path)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
        except OSError:
            pass

    def set_custom_instructions(self, text: str) -> str:
        with self._lock:
            self._state["custom_instructions"] = (text or "").strip()[:4000]
            self._save()
            return self._state["custom_instructions"]

    def get_custom_instructions(self) -> str:
        with self._lock:
            return self._state.get("custom_instructions", "")

    def add_goal(self, title: str, *, details: str = "", next_check_s: float = 3600.0) -> dict[str, Any]:
        clean = (title or "").strip()
        if not clean:
            raise ValueError("Goal title is required.")
        now = time.time()
        goal = {
            "id": f"goal_{uuid.uuid4().hex[:8]}",
            "title": clean[:200],
            "details": (details or "").strip()[:1000],
            "status": "active",
            "created_at": now,
            "updated_at": now,
            "next_check_at": now + max(60.0, float(next_check_s)),
            "notes": [],
        }
        with self._lock:
            self._state["goals"].append(goal)
            self._state["goals"] = self._state["goals"][-50:]
            self._save()
        if callable(self.on_goal_update):
            try:
                self.on_goal_update(dict(goal))
            except Exception:
                pass
        return goal

    def complete_goal(self, goal_id: str, summary: str = "") -> dict[str, Any] | None:
        with self._lock:
            for goal in self._state["goals"]:
                if goal["id"] == goal_id:
                    goal["status"] = "completed"
                    goal["updated_at"] = time.time()
                    if summary:
                        goal["notes"].append(summary.strip()[:400])
                    self._save()
                    return dict(goal)
        return None

    def ask_clarification(
        self,
        question: str,
        *,
        options: list[str] | None = None,
        goal_id: str = "",
        context: str = "",
    ) -> dict[str, Any]:
        """Queue a crisp clarifying question for the user (Dot-style)."""
        clean = (question or "").strip()
        if not clean:
            raise ValueError("Question text is required.")
        item = {
            "id": f"q_{uuid.uuid4().hex[:8]}",
            "question": clean[:400],
            "options": [str(o).strip()[:80] for o in (options or ()) if str(o).strip()][:4],
            "goal_id": goal_id,
            "context": (context or "").strip()[:400],
            "status": "pending",
            "answer": "",
            "created_at": time.time(),
            "answered_at": None,
        }
        with self._lock:
            self._state["questions"].append(item)
            self._state["questions"] = self._state["questions"][-50:]
            self._save()
        if callable(self.on_question):
            try:
                self.on_question(dict(item))
            except Exception:
                pass
        return item

    def answer_question(self, question_id: str, answer: str) -> dict[str, Any] | None:
        clean_ans = (answer or "").strip()
        with self._lock:
            for item in self._state["questions"]:
                if item["id"] == question_id:
                    item["answer"] = clean_ans[:1000]
                    item["status"] = "answered"
                    item["answered_at"] = time.time()
                    if item.get("goal_id") and clean_ans:
                        for goal in self._state["goals"]:
                            if goal["id"] == item["goal_id"]:
                                goal["notes"].append(f"User replied: {clean_ans[:200]}")
                                goal["updated_at"] = time.time()
                    self._save()
                    return dict(item)
        return None

    def pending_questions(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(q) for q in self._state["questions"] if q.get("status") == "pending"]

    def active_goals(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(g) for g in self._state["goals"] if g.get("status") == "active"]

    def detect_ambiguity(self, user_prompt: str) -> dict[str, Any] | None:
        """Lightweight heuristic returning a clarifying question when a request is genuinely ambiguous."""
        text = (user_prompt or "").strip().lower()
        if not text:
            return None
        if any(p in text for p in ("delete all", "remove all", "clean up everything", "wipe")):
            return {
                "question": "Which specific folder or file pattern should I delete? I'll pause before removing anything.",
                "options": ["Only temp/downloads files", "Show me the list first", "Cancel"],
            }
        if text in {"send it", "reply to them", "message him", "message her", "email them"}:
            return {
                "question": "Who should I message and what exact text would you like me to send?",
                "options": ["Draft first for review", "Cancel"],
            }
        if text in {"fix it", "do it", "handle it", "make it better"}:
            return {
                "question": "Which task or open window should I focus on first?",
                "options": ["Active window", "Latest background task"],
            }
        return None

    def run_proactive_tick(self, *, now: float | None = None) -> list[dict[str, Any]]:
        """Check due active goals without performing any unauthorized mutations."""
        ts = time.time() if now is None else now
        due_goals: list[dict[str, Any]] = []
        with self._lock:
            self._state["last_tick_at"] = ts
            for goal in self._state["goals"]:
                if goal.get("status") == "active" and ts >= float(goal.get("next_check_at", 0.0)):
                    goal["next_check_at"] = ts + 3600.0
                    due_goals.append(dict(goal))
            self._save()
        return due_goals

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active_goals": [dict(g) for g in self._state["goals"] if g.get("status") == "active"][-10:],
                "pending_questions": [dict(q) for q in self._state["questions"] if q.get("status") == "pending"][-10:],
                "custom_instructions": self._state.get("custom_instructions", ""),
                "last_tick_at": self._state.get("last_tick_at", 0.0),
            }
