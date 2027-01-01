"""Real-time session/weekly usage & estimated cost metering with configurable pause notices."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from typing import Any, Callable


class UsageMeter:
    """Tracks real live audio seconds, video frames, and tokens — never fabricates telemetry."""

    def __init__(
        self,
        path: str | None = None,
        *,
        weekly_budget_usd: float | None = None,
        pause_pct: float | None = None,
        on_notice: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(root, "data", "usage_stats.json")
        self._lock = threading.RLock()
        try:
            self.weekly_budget_usd = max(0.5, float(weekly_budget_usd or os.getenv("VICTOR_WEEKLY_BUDGET_USD", "10.0")))
        except ValueError:
            self.weekly_budget_usd = 10.0
        try:
            self.pause_pct = max(5.0, min(100.0, float(pause_pct or os.getenv("VICTOR_USAGE_PAUSE_PCT", "50.0"))))
        except ValueError:
            self.pause_pct = 50.0
        self.on_notice = on_notice
        self._pause_acknowledged = False
        self._notified_milestones: set[int] = set()
        self.session_started_at = time.time()
        self.session = self._empty_bucket()
        self.weekly = self._load_weekly()

    @staticmethod
    def _empty_bucket() -> dict[str, float]:
        return {
            "audio_in_seconds": 0.0,
            "audio_out_seconds": 0.0,
            "video_frames": 0.0,
            "text_tokens_in": 0.0,
            "text_tokens_out": 0.0,
            "tool_calls": 0.0,
            "estimated_usd": 0.0,
        }

    def _current_week_key(self) -> str:
        t = time.gmtime()
        return time.strftime("%Y-W%W", t)

    def _load_weekly(self) -> dict[str, Any]:
        week_key = self._current_week_key()
        try:
            if os.path.exists(self.path):
                with open(self.path, "r", encoding="utf-8") as handle:
                    raw = json.load(handle)
                if isinstance(raw, dict) and raw.get("week_key") == week_key:
                    bucket = self._empty_bucket()
                    for k in bucket:
                        bucket[k] = float(raw.get("stats", {}).get(k, 0.0))
                    return {"week_key": week_key, "stats": bucket}
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        return {"week_key": week_key, "stats": self._empty_bucket()}

    def _save_weekly(self) -> None:
        parent = os.path.dirname(self.path) or "."
        try:
            os.makedirs(parent, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".usage_", suffix=".tmp", dir=parent)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(self.weekly, handle, indent=2)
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

    def _add(self, field: str, amount: float, unit_cost_usd: float, *, persist: bool = False) -> dict[str, Any] | None:
        if amount <= 0:
            return None
        cost = amount * unit_cost_usd
        notice: dict[str, Any] | None = None
        with self._lock:
            self.session[field] += amount
            self.session["estimated_usd"] += cost
            wk = self.weekly["stats"]
            wk[field] += amount
            wk["estimated_usd"] += cost
            if persist:
                self._save_weekly()
            pct = (wk["estimated_usd"] / self.weekly_budget_usd) * 100.0
            for milestone in (10, 20, 30, 40, int(self.pause_pct)):
                if pct >= milestone and milestone not in self._notified_milestones:
                    self._notified_milestones.add(milestone)
                    pause_now = milestone >= int(self.pause_pct) and not self._pause_acknowledged
                    notice = {
                        "level": "pause" if pause_now else "info",
                        "milestone_pct": milestone,
                        "usage_pct": round(pct, 1),
                        "estimated_usd": round(wk["estimated_usd"], 4),
                        "budget_usd": self.weekly_budget_usd,
                        "message": (
                            f"Weekly usage reached {pct:.1f}% (${wk['estimated_usd']:.2f}/${self.weekly_budget_usd:.2f}). Paused until you continue."
                            if pause_now
                            else f"Weekly usage reached {pct:.1f}% of your ${self.weekly_budget_usd:.2f} allowance."
                        ),
                    }
        if notice and callable(self.on_notice):
            try:
                self.on_notice(notice)
            except Exception:
                pass
        return notice

    def record_audio_in(self, seconds: float) -> dict[str, Any] | None:
        return self._add("audio_in_seconds", seconds, 0.0005)

    def record_audio_out(self, seconds: float) -> dict[str, Any] | None:
        return self._add("audio_out_seconds", seconds, 0.0020)

    def record_video_frame(self, count: int = 1) -> dict[str, Any] | None:
        return self._add("video_frames", float(count), 0.00025, persist=False)

    def record_text_tokens(self, tokens_in: int = 0, tokens_out: int = 0) -> dict[str, Any] | None:
        n1 = self._add("text_tokens_in", float(max(0, tokens_in)), 0.0000005)
        n2 = self._add("text_tokens_out", float(max(0, tokens_out)), 0.0000030, persist=True)
        return n2 or n1

    def record_tool_call(self, count: int = 1) -> dict[str, Any] | None:
        return self._add("tool_calls", float(count), 0.0, persist=True)

    def acknowledge_pause(self) -> None:
        with self._lock:
            self._pause_acknowledged = True

    def should_pause(self) -> bool:
        with self._lock:
            if self._pause_acknowledged:
                return False
            pct = (self.weekly["stats"]["estimated_usd"] / self.weekly_budget_usd) * 100.0
            return pct >= self.pause_pct

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            wk = dict(self.weekly["stats"])
            pct = min(100.0, round((wk["estimated_usd"] / self.weekly_budget_usd) * 100.0, 1))
            return {
                "week_key": self.weekly["week_key"],
                "usage_pct": pct,
                "pause_pct": self.pause_pct,
                "paused": self.should_pause(),
                "budget_usd": self.weekly_budget_usd,
                "estimated_usd": round(wk["estimated_usd"], 4),
                "session_seconds": round(time.time() - self.session_started_at, 1),
                "session": {k: round(v, 4) for k, v in self.session.items()},
                "weekly": {k: round(v, 4) for k, v in wk.items()},
            }
