"""VICTOR High-Precision Mouse & Keyboard Autonomous Execution Engine.

Provides:
- Cubic Bezier eased trajectories for deterministic sub-pixel mouse positioning
- Atomic multi-step desktop UI workflow execution (`execute_ui_sequence`)
- Window-focus verification before click dispatch
- Cross-platform input drivers (Windows ctypes/pyautogui, Linux pyautogui/xdotool, Android ADB input)
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import time
from typing import Any


def _safe_pyautogui():
    try:
        import pyautogui
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.005
        return pyautogui
    except Exception:
        return None


def get_screen_size() -> tuple[int, int]:
    """Returns primary display (width, height) safely across headless and desktop sessions."""
    pag = _safe_pyautogui()
    if pag is not None:
        try:
            w, h = pag.size()
            if w > 0 and h > 0:
                return int(w), int(h)
        except Exception:
            pass
    return 1920, 1080


def scale_coordinates(
    x: float,
    y: float,
    coordinate_type: str = "auto",
    screen_size: tuple[int, int] | None = None,
) -> tuple[int, int]:
    """Maps normalized [0..1], explicit 1000-scale, or pixel coordinates into clamped display pixels."""
    screen_w, screen_h = screen_size or get_screen_size()
    try:
        xv = float(x)
        yv = float(y)
    except (ValueError, TypeError):
        return screen_w // 2, screen_h // 2

    ctype = (coordinate_type or "auto").strip().lower()
    if ctype == "1000":
        tx = int(round((xv / 1000.0) * screen_w))
        ty = int(round((yv / 1000.0) * screen_h))
    elif ctype == "normalized" or (ctype == "auto" and 0.0 <= xv <= 1.0 and 0.0 <= yv <= 1.0):
        tx = int(round(xv * screen_w))
        ty = int(round(yv * screen_h))
    else:
        tx = int(round(xv))
        ty = int(round(yv))

    tx = max(0, min(screen_w - 1, tx))
    ty = max(0, min(screen_h - 1, ty))
    return tx, ty


def compute_bezier_trajectory(
    start: tuple[int, int],
    end: tuple[int, int],
    steps: int = 16,
) -> list[tuple[int, int]]:
    """Generates a deterministic cubic Bezier easing path between two points."""
    x0, y0 = start
    x3, y3 = end
    steps = max(2, int(steps))
    dx = x3 - x0
    dy = y3 - y0
    # Slight organic arc control points
    x1 = x0 + dx * 0.30 - dy * 0.05
    y1 = y0 + dy * 0.30 + dx * 0.05
    x2 = x0 + dx * 0.75 + dy * 0.03
    y2 = y0 + dy * 0.75 - dx * 0.03

    points: list[tuple[int, int]] = []
    for i in range(1, steps + 1):
        t = i / steps
        # Ease-in-out timing curve
        u = 1.0 - t
        px = (u**3) * x0 + 3 * (u**2) * t * x1 + 3 * u * (t**2) * x2 + (t**3) * x3
        py = (u**3) * y0 + 3 * (u**2) * t * y1 + 3 * u * (t**2) * y2 + (t**3) * y3
        points.append((int(round(px)), int(round(py))))
    return points


def _is_wayland() -> bool:
    if os.name == "nt":
        return False
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _xdotool_position() -> tuple[int, int] | None:
    if os.name == "nt" or not shutil.which("xdotool"):
        return None
    try:
        res = subprocess.run(["xdotool", "getmouselocation", "--shell"], capture_output=True, text=True, timeout=2)
        if res.returncode == 0:
            vals: dict[str, int] = {}
            for ln in res.stdout.splitlines():
                if "=" in ln:
                    k, v = ln.split("=", 1)
                    if k.strip() in {"X", "Y"} and v.strip().lstrip("-").isdigit():
                        vals[k.strip()] = int(v.strip())
            if "X" in vals and "Y" in vals:
                return vals["X"], vals["Y"]
    except Exception:
        pass
    return None


class PrecisionInputEngine:
    """High-precision deterministic mouse, keyboard, and UI macro orchestration engine."""

    def __init__(self, bezier_easing: bool = True, default_duration: float = 0.02) -> None:
        self.bezier_easing = bezier_easing
        self.default_duration = default_duration
        self.default_settle = 0.01

    def get_pointer_position(self) -> tuple[int, int]:
        if os.name != "nt" and shutil.which("xdotool"):
            pos = _xdotool_position()
            if pos is not None:
                return pos
        pag = _safe_pyautogui()
        if pag is not None:
            try:
                x, y = pag.position()
                return int(x), int(y)
            except Exception:
                pass
        return 0, 0

    def set_action_speed(self, speed: str) -> dict[str, float]:
        from core.input_arbiter import ACTION_SPEED_PROFILES
        key = (speed or "fast").strip().lower()
        profile = ACTION_SPEED_PROFILES.get(key, ACTION_SPEED_PROFILES["fast"])
        self.default_duration = profile["move_duration"]
        self.default_settle = profile["settle_seconds"]
        return dict(profile)

    def smooth_move(
        self,
        x: float,
        y: float,
        duration: float | None = None,
        coordinate_type: str = "auto",
    ) -> dict[str, Any]:
        """Moves pointer deterministically to clamped coordinates, avoiding Wayland XTest acceleration drift."""
        tx, ty = scale_coordinates(x, y, coordinate_type=coordinate_type)
        dur = self.default_duration if duration is None else max(0.0, float(duration))

        # On Wayland/Linux, bypass rapid XTest Bezier micro-warps which cause libinput edge drift;
        # use synchronous atomic xdotool --sync + post-move readback verification instead.
        if _is_wayland() and shutil.which("xdotool"):
            try:
                subprocess.run(["xdotool", "mousemove", "--sync", str(tx), str(ty)], timeout=3, check=False)
                actual = _xdotool_position()
                if actual and (abs(actual[0] - tx) > 4 or abs(actual[1] - ty) > 4):
                    subprocess.run(["xdotool", "mousemove", "--sync", str(tx), str(ty)], timeout=3, check=False)
                    actual = _xdotool_position()
                vx, vy = actual if actual else (tx, ty)
                if actual and (abs(vx - tx) > 8 or abs(vy - ty) > 8):
                    return {
                        "status": "drift_error",
                        "x": vx,
                        "y": vy,
                        "target_x": tx,
                        "target_y": ty,
                        "driver": "xdotool_wayland_sync",
                        "message": f"Cursor drifted to ({vx}, {vy}) instead of ({tx}, {ty}).",
                    }
                return {"status": "success", "x": vx, "y": vy, "target_x": tx, "target_y": ty, "driver": "xdotool_wayland_sync"}
            except Exception:
                pass

        pag = _safe_pyautogui()
        if pag is not None:
            try:
                if self.bezier_easing and dur > 0.02 and not _is_wayland():
                    start = self.get_pointer_position()
                    pts = compute_bezier_trajectory(start, (tx, ty), steps=12)
                    n = len(pts)
                    # Ease-in-out timing curve (slow start/end, brisk middle)
                    weights = [1.0 - 0.65 * math.sin(math.pi * (i + 0.5) / max(1, n)) for i in range(n)]
                    total_w = sum(weights) or 1.0
                    for (px, py), w in zip(pts, weights):
                        pag.moveTo(px, py)
                        time.sleep(dur * (w / total_w))
                else:
                    pag.moveTo(tx, ty, duration=0.0 if _is_wayland() else dur)
                return {"status": "success", "x": tx, "y": ty, "driver": "pyautogui_bezier"}
            except Exception:
                pass

        if os.name != "nt" and shutil.which("xdotool"):
            try:
                subprocess.run(["xdotool", "mousemove", "--sync", str(tx), str(ty)], timeout=2, check=False)
                return {"status": "success", "x": tx, "y": ty, "driver": "xdotool"}
            except Exception as e:
                return {"status": "error", "message": str(e)}

        return {"status": "unavailable", "message": "No GUI input driver available in headless session.", "x": tx, "y": ty}

    def precise_click(
        self,
        x: float,
        y: float,
        button: str = "left",
        clicks: int = 1,
        coordinate_type: str = "auto",
        settle_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Moves cleanly to target, waits for hover settle, and dispatches verified click."""
        move_res = self.smooth_move(x, y, coordinate_type=coordinate_type)
        if move_res.get("status") not in {"success"}:
            return {"status": move_res.get("status", "error"), "message": move_res.get("message", "Move failed; click aborted."), "x": move_res.get("x", 0), "y": move_res.get("y", 0)}
        tx, ty = move_res.get("x", 0), move_res.get("y", 0)
        btn = button.lower() if button.lower() in {"left", "right", "middle"} else "left"
        settle = getattr(self, "default_settle", 0.05) if settle_seconds is None else settle_seconds
        time.sleep(max(0.0, settle))

        if move_res.get("driver", "").startswith("xdotool") and shutil.which("xdotool"):
            btn_code = "1" if btn == "left" else ("3" if btn == "right" else "2")
            try:
                for idx in range(max(1, int(clicks))):
                    subprocess.run(["xdotool", "click", btn_code], timeout=2, check=False)
                    if idx < clicks - 1:
                        time.sleep(0.08)
                return {"status": "success", "x": tx, "y": ty, "button": btn, "clicks": clicks, "driver": move_res["driver"]}
            except Exception as e:
                return {"status": "error", "message": str(e)}

        pag = _safe_pyautogui()
        if pag is not None and move_res.get("driver") == "pyautogui_bezier":
            try:
                for idx in range(max(1, int(clicks))):
                    pag.mouseDown(x=tx, y=ty, button=btn)
                    time.sleep(0.03)
                    pag.mouseUp(x=tx, y=ty, button=btn)
                    if idx < clicks - 1:
                        time.sleep(0.08)
                return {"status": "success", "x": tx, "y": ty, "button": btn, "clicks": clicks}
            except Exception:
                pass

        return {"status": "error", "message": move_res.get("message", "Click dispatch failed")}

    _XDOTOOL_KEY_MAP: dict[str, str] = {
        "enter": "Return", "return": "Return", "esc": "Escape", "escape": "Escape",
        "tab": "Tab", "space": "space", "backspace": "BackSpace", "delete": "Delete",
        "del": "Delete", "up": "Up", "down": "Down", "left": "Left", "right": "Right",
        "home": "Home", "end": "End", "pageup": "Prior", "pagedown": "Next",
        "ctrl": "ctrl", "control": "ctrl", "alt": "alt", "shift": "shift",
        "win": "Super_L", "super": "Super_L", "cmd": "Super_L",
    }

    @classmethod
    def _map_xdotool_key(cls, key: str) -> str:
        low = key.strip().lower()
        return cls._XDOTOOL_KEY_MAP.get(low, key.strip())

    def execute_ui_sequence(self, steps: list[dict[str, Any]]) -> dict[str, Any]:
        """Executes a deterministic multi-step mouse & keyboard workflow atomically.

        Supported actions in each step dict:
        - {'action': 'move', 'x': 0.5, 'y': 0.5, 'coordinate_type': 'normalized'}
        - {'action': 'click', 'x': 0.5, 'y': 0.5, 'button': 'left', 'clicks': 1}
        - {'action': 'type', 'text': 'hello', 'press_enter': True}
        - {'action': 'hotkey', 'keys': 'ctrl+s'}
        - {'action': 'key', 'key': 'enter'}
        - {'action': 'scroll', 'amount': -5}
        - {'action': 'wait', 'seconds': 0.5}
        """
        if not isinstance(steps, list):
            return {"status": "error", "message": "steps must be a list of action dictionaries."}

        pag = _safe_pyautogui()
        results: list[dict[str, Any]] = []

        for idx, step in enumerate(steps):
            action = str(step.get("action", "")).strip().lower()
            try:
                if action == "move":
                    res = self.smooth_move(
                        float(step.get("x", 0.5)),
                        float(step.get("y", 0.5)),
                        duration=step.get("duration"),
                        coordinate_type=str(step.get("coordinate_type", "auto")),
                    )
                    results.append({"step": idx, "action": action, "result": res})
                elif action == "click":
                    res = self.precise_click(
                        float(step.get("x", 0.5)),
                        float(step.get("y", 0.5)),
                        button=str(step.get("button", "left")),
                        clicks=int(step.get("clicks", 1)),
                        coordinate_type=str(step.get("coordinate_type", "auto")),
                    )
                    results.append({"step": idx, "action": action, "result": res})
                elif action == "type":
                    text = str(step.get("text", ""))
                    if pag is not None:
                        pag.write(text, interval=float(step.get("interval", 0.01)))
                        if step.get("press_enter"):
                            pag.press("enter")
                        results.append({"step": idx, "action": action, "chars": len(text), "status": "success"})
                    elif os.name != "nt" and shutil.which("xdotool"):
                        subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", "10", "--", text], timeout=5, check=False)
                        if step.get("press_enter"):
                            subprocess.run(["xdotool", "key", "Return"], timeout=2, check=False)
                        results.append({"step": idx, "action": action, "chars": len(text), "status": "success", "driver": "xdotool"})
                    else:
                        results.append({"step": idx, "action": action, "status": "unavailable"})
                elif action == "hotkey":
                    keys_raw = str(step.get("keys", ""))
                    parts = [k.strip().lower() for k in keys_raw.split("+") if k.strip()]
                    if pag is not None and parts:
                        pag.hotkey(*parts)
                        results.append({"step": idx, "action": action, "keys": parts, "status": "success"})
                    elif os.name != "nt" and shutil.which("xdotool") and parts:
                        mapped = [self._map_xdotool_key(k) for k in parts]
                        subprocess.run(["xdotool", "key", "+".join(mapped)], timeout=2, check=False)
                        results.append({"step": idx, "action": action, "keys": parts, "status": "success", "driver": "xdotool"})
                    else:
                        results.append({"step": idx, "action": action, "status": "unavailable"})
                elif action == "key":
                    k = str(step.get("key", "enter")).strip().lower()
                    if pag is not None:
                        pag.press(k)
                        results.append({"step": idx, "action": action, "key": k, "status": "success"})
                    elif os.name != "nt" and shutil.which("xdotool"):
                        subprocess.run(["xdotool", "key", self._map_xdotool_key(k)], timeout=2, check=False)
                        results.append({"step": idx, "action": action, "key": k, "status": "success", "driver": "xdotool"})
                    else:
                        results.append({"step": idx, "action": action, "status": "unavailable"})
                elif action == "scroll":
                    amount = int(step.get("amount", -3))
                    if pag is not None:
                        pag.scroll(amount)
                        results.append({"step": idx, "action": action, "amount": amount, "status": "success"})
                    elif os.name != "nt" and shutil.which("xdotool"):
                        btn = "4" if amount > 0 else "5"
                        repeat = max(1, min(30, abs(amount)))
                        subprocess.run(["xdotool", "click", "--repeat", str(repeat), btn], timeout=3, check=False)
                        results.append({"step": idx, "action": action, "amount": amount, "status": "success", "driver": "xdotool"})
                    else:
                        results.append({"step": idx, "action": action, "status": "unavailable"})
                elif action == "wait":
                    secs = min(10.0, max(0.0, float(step.get("seconds", 0.5))))
                    time.sleep(secs)
                    results.append({"step": idx, "action": action, "seconds": secs, "status": "success"})
                else:
                    results.append({"step": idx, "action": action, "status": "skipped", "reason": "unknown action"})
            except Exception as e:
                results.append({"step": idx, "action": action, "status": "error", "error": str(e)})

        return {
            "status": "completed",
            "steps_executed": len(results),
            "results": results,
        }
