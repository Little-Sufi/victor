"""Human-first input arbiter: yield-to-user preemption, global hotkeys, speed tiers, and focus lock."""

from __future__ import annotations

import os
import platform
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable


ACTION_SPEED_PROFILES: dict[str, dict[str, float]] = {
    "deliberate": {"move_duration": 0.45, "settle_seconds": 0.20},
    "balanced": {"move_duration": 0.16, "settle_seconds": 0.05},
    "fast": {"move_duration": 0.02, "settle_seconds": 0.01},
}

VALID_FOCUS_MODES = ("automatic", "always", "never")


@dataclass(frozen=True)
class ArbiterSnapshot:
    paused: bool
    reason: str
    action_speed: str
    focus_mode: str
    last_yield_at: float
    emergency_stops: int
    hotkey_backend: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "paused": self.paused,
            "reason": self.reason,
            "action_speed": self.action_speed,
            "focus_mode": self.focus_mode,
            "last_yield_at": self.last_yield_at,
            "emergency_stops": self.emergency_stops,
            "hotkey_backend": self.hotkey_backend,
        }


class InputArbiter:
    """Guarantees physical human mouse/keyboard always preempts automated agent control.

    Features:
    - Marks synthetic agent input windows so VICTOR never yields to its own actions.
    - Immediately pauses dispatch & invokes ``on_release_keys`` on real user mouse/keyboard input.
    - Double-Escape within ``1.0s`` triggers emergency stop (``on_emergency_stop``).
    - Global hotkeys via optional ``pynput`` listener:
      ``Ctrl+Space`` (macOS) / ``Ctrl+Shift+Space`` (Win/Linux) toggles the pill;
      ``Ctrl+D`` / ``Cmd+D`` toggles Voice <-> Typing.
    """

    def __init__(
        self,
        *,
        action_speed: str = "fast",
        focus_mode: str = "automatic",
        mouse_yield_px: float = 18.0,
        double_esc_window_s: float = 1.0,
        on_yield: Callable[[str], None] | None = None,
        on_resume: Callable[[], None] | None = None,
        on_emergency_stop: Callable[[], None] | None = None,
        on_toggle_shell: Callable[[], None] | None = None,
        on_toggle_input_mode: Callable[[], None] | None = None,
        on_release_keys: Callable[[], None] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self.mouse_yield_px = max(4.0, float(mouse_yield_px))
        self.double_esc_window_s = max(0.3, float(double_esc_window_s))
        self._action_speed = self._normalize_speed(action_speed)
        self._focus_mode = self._normalize_focus(focus_mode)
        self._paused = False
        self._pause_reason = ""
        self._last_yield_at = 0.0
        self._emergency_stops = 0
        self._synthetic_until = 0.0
        self._last_mouse_pos: tuple[float, float] | None = None
        self._last_esc_time = 0.0
        self._esc_count = 0
        self._modifiers: set[str] = set()
        self._kb_listener: Any | None = None
        self._mouse_listener: Any | None = None
        self.hotkey_backend = "manual"

        self.on_yield = on_yield
        self.on_resume = on_resume
        self.on_emergency_stop = on_emergency_stop
        self.on_toggle_shell = on_toggle_shell
        self.on_toggle_input_mode = on_toggle_input_mode
        self.on_release_keys = on_release_keys

    @staticmethod
    def _normalize_speed(speed: str) -> str:
        s = (speed or "fast").strip().lower()
        return s if s in ACTION_SPEED_PROFILES else "fast"

    @staticmethod
    def _normalize_focus(mode: str) -> str:
        m = (mode or "automatic").strip().lower()
        return m if m in VALID_FOCUS_MODES else "automatic"

    @property
    def is_paused(self) -> bool:
        with self._lock:
            return self._paused

    @property
    def action_speed(self) -> str:
        with self._lock:
            return self._action_speed

    def set_action_speed(self, speed: str) -> str:
        with self._lock:
            self._action_speed = self._normalize_speed(speed)
            return self._action_speed

    def speed_profile(self) -> dict[str, float]:
        with self._lock:
            return dict(ACTION_SPEED_PROFILES[self._action_speed])

    @property
    def focus_mode(self) -> str:
        with self._lock:
            return self._focus_mode

    def set_focus_mode(self, mode: str) -> str:
        with self._lock:
            self._focus_mode = self._normalize_focus(mode)
            return self._focus_mode

    def snapshot(self) -> ArbiterSnapshot:
        with self._lock:
            return ArbiterSnapshot(
                paused=self._paused,
                reason=self._pause_reason,
                action_speed=self._action_speed,
                focus_mode=self._focus_mode,
                last_yield_at=self._last_yield_at,
                emergency_stops=self._emergency_stops,
                hotkey_backend=self.hotkey_backend,
            )

    def mark_synthetic_input(self, duration_s: float = 0.35, *, now: float | None = None) -> None:
        base = time.monotonic() if now is None else now
        with self._lock:
            self._synthetic_until = max(self._synthetic_until, base + max(0.05, float(duration_s)))

    def is_synthetic_window(self, now: float | None = None) -> bool:
        ts = time.monotonic() if now is None else now
        with self._lock:
            return ts < self._synthetic_until

    def yield_to_user(self, reason: str, *, now: float | None = None) -> bool:
        """Pause agent control immediately and release held keys (fail-closed)."""
        ts = time.monotonic() if now is None else now
        with self._lock:
            already = self._paused
            self._paused = True
            self._pause_reason = reason
            self._last_yield_at = ts
        if callable(self.on_release_keys):
            try:
                self.on_release_keys()
            except Exception:
                pass
        if not already and callable(self.on_yield):
            try:
                self.on_yield(reason)
            except Exception:
                pass
        return not already

    def resume(self) -> None:
        with self._lock:
            was_paused = self._paused
            self._paused = False
            self._pause_reason = ""
        if was_paused and callable(self.on_resume):
            try:
                self.on_resume()
            except Exception:
                pass

    def handle_pointer_move(self, x: float, y: float, *, agent_active: bool = True, now: float | None = None) -> bool:
        """Return True if physical mouse motion preempted agent control."""
        ts = time.monotonic() if now is None else now
        with self._lock:
            prev = self._last_mouse_pos
            self._last_mouse_pos = (float(x), float(y))
            if not agent_active or ts < self._synthetic_until or prev is None:
                return False
            dist = ((float(x) - prev[0]) ** 2 + (float(y) - prev[1]) ** 2) ** 0.5
        if dist >= self.mouse_yield_px:
            return self.yield_to_user("Physical mouse movement detected", now=ts)
        return False

    def handle_key_event(
        self,
        key_name: str,
        *,
        is_press: bool = True,
        agent_active: bool = True,
        in_text_input: bool = False,
        now: float | None = None,
    ) -> str | None:
        """Process a key event for global hotkeys, Esc-Esc emergency abort, and yield-to-user.

        Returns an event name (``'toggle_shell'``, ``'toggle_input_mode'``, ``'emergency_stop'``,
        ``'yield'``) or ``None``.
        """
        ts = time.monotonic() if now is None else now
        k = (key_name or "").strip().lower()

        # Track modifiers
        if k in {"ctrl", "ctrl_l", "ctrl_r", "control"}:
            with self._lock:
                (self._modifiers.add if is_press else self._modifiers.discard)("ctrl")
            return None
        if k in {"shift", "shift_l", "shift_r"}:
            with self._lock:
                (self._modifiers.add if is_press else self._modifiers.discard)("shift")
            return None
        if k in {"cmd", "cmd_l", "cmd_r", "super", "meta"}:
            with self._lock:
                (self._modifiers.add if is_press else self._modifiers.discard)("cmd")
            return None
        if not is_press:
            return None

        with self._lock:
            mods = set(self._modifiers)

        # Global shell toggle: Ctrl+Space (macOS) or Ctrl+Shift+Space (Win/Linux)
        is_mac = platform.system() == "Darwin"
        if k == "space":
            if (is_mac and "ctrl" in mods) or (not is_mac and "ctrl" in mods and "shift" in mods):
                if callable(self.on_toggle_shell):
                    self.on_toggle_shell()
                return "toggle_shell"

        # Voice <-> Typing toggle: Cmd+D (macOS) or Ctrl+D (Win/Linux)
        if k == "d" and (("cmd" in mods and is_mac) or ("ctrl" in mods and "shift" not in mods)):
            if callable(self.on_toggle_input_mode):
                self.on_toggle_input_mode()
            return "toggle_input_mode"

        # Double-Escape within 1.0s outside text inputs -> Emergency stop!
        if k in {"esc", "escape"} and not in_text_input:
            with self._lock:
                if ts - self._last_esc_time <= self.double_esc_window_s:
                    self._esc_count += 1
                else:
                    self._esc_count = 1
                self._last_esc_time = ts
                triggered = self._esc_count >= 2
                if triggered:
                    self._esc_count = 0
                    self._emergency_stops += 1
            if triggered:
                self.yield_to_user("Emergency stop (Esc ×2)", now=ts)
                if callable(self.on_emergency_stop):
                    try:
                        self.on_emergency_stop()
                    except Exception:
                        pass
                return "emergency_stop"
            return None

        # Any real non-synthetic keypress while agent is acting yields control
        if agent_active and not in_text_input and not self.is_synthetic_window(now=ts):
            if self.yield_to_user(f"Physical keypress detected ({k})", now=ts):
                return "yield"
        return None

    def start_global_listeners(self, agent_active_fn: Callable[[], bool] | None = None) -> bool:
        """Start optional ``pynput`` global mouse/keyboard listeners (no-op in headless envs)."""
        if os.getenv("VICTOR_DISABLE_GLOBAL_HOTKEYS", "").strip() == "1":
            return False
        try:
            from pynput import keyboard, mouse  # type: ignore
        except Exception:
            self.hotkey_backend = "manual"
            return False

        def _key_str(key: Any) -> str:
            if hasattr(key, "char") and key.char:
                return str(key.char).lower()
            name = getattr(key, "name", "")
            return str(name).lower() if name else str(key).lower()

        def _active() -> bool:
            return bool(agent_active_fn()) if callable(agent_active_fn) else False

        try:
            self._kb_listener = keyboard.Listener(
                on_press=lambda k: self.handle_key_event(_key_str(k), is_press=True, agent_active=_active()),
                on_release=lambda k: self.handle_key_event(_key_str(k), is_press=False, agent_active=_active()),
            )
            self._mouse_listener = mouse.Listener(
                on_move=lambda x, y: self.handle_pointer_move(x, y, agent_active=_active()),
            )
            self._kb_listener.daemon = True
            self._mouse_listener.daemon = True
            self._kb_listener.start()
            self._mouse_listener.start()
            self.hotkey_backend = "pynput"
            return True
        except Exception:
            self.stop_global_listeners()
            return False

    def stop_global_listeners(self) -> None:
        for attr in ("_kb_listener", "_mouse_listener"):
            listener = getattr(self, attr, None)
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
                setattr(self, attr, None)
        self.hotkey_backend = "manual"
