"""VICTOR Context Grasp, Negation-Aware Browser Tab Controller & Deterministic Media Seeker.

Solves:
1. Tab Closure Errors (verifies active tab/window title and exclusion lists before closing).
2. Media Seek Failures (parses timestamps like '23:00' and routes via MPRIS/playerctl or focused GUI shortcuts).
3. Command Grasp Failures (deterministic intent/negation/timestamp extraction).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from typing import Any


def parse_timestamp_seconds(value: str) -> tuple[bool, float]:
    """Parses '23:00', '1:23:45', '23m', '+30s', '-15s', or '1380' into (is_relative, seconds)."""
    raw = (value or "").strip().lower()
    if not raw:
        raise ValueError("Empty timestamp value.")

    is_relative = raw.startswith(("+", "-"))
    sign = -1.0 if raw.startswith("-") else 1.0
    clean = raw.lstrip("+-").strip()

    # HH:MM:SS or MM:SS
    if ":" in clean:
        parts = [p.strip() for p in clean.split(":")]
        if not all(p.replace(".", "", 1).isdigit() for p in parts):
            raise ValueError(f"Invalid clock timestamp: {value}")
        nums = [float(p) for p in parts]
        if len(nums) == 2:
            return is_relative, sign * (nums[0] * 60.0 + nums[1])
        if len(nums) == 3:
            return is_relative, sign * (nums[0] * 3600.0 + nums[1] * 60.0 + nums[2])
        raise ValueError(f"Unsupported clock format: {value}")

    # Unit suffixes: 1h30m, 23m, 45s
    unit_matches = re.findall(r"(\d+(?:\.\d+)?)\s*([hms])", clean)
    if unit_matches:
        total = 0.0
        for num_str, unit in unit_matches:
            val = float(num_str)
            if unit == "h":
                total += val * 3600.0
            elif unit == "m":
                total += val * 60.0
            else:
                total += val
        return is_relative, sign * total

    # Plain number (seconds)
    if clean.replace(".", "", 1).isdigit():
        return is_relative, sign * float(clean)

    raise ValueError(f"Could not parse timestamp '{value}'.")


def parse_user_intent(command_text: str) -> dict[str, Any]:
    """Deterministically parses exclusions, targets, and media timestamps to prevent misinterpretation."""
    text = (command_text or "").strip()
    lower = text.lower()

    # 1. Media seek intent detection (allows object nouns like 'the movie' before timestamp)
    seek_match = re.search(
        r"(?:skip|seek|jump|fast[- ]?forward|rewind|go)\b[^\d+-]{0,40}?([+-]?\d{1,2}:\d{2}(?::\d{2})?|[+-]?\d+\s*[hms](?:\s*\d+\s*[ms])?)",
        lower,
    )
    if seek_match:
        ts_raw = seek_match.group(1)
        is_rel, secs = parse_timestamp_seconds(ts_raw)
        return {
            "intent": "seek_media",
            "timestamp_raw": ts_raw,
            "is_relative": is_rel,
            "seconds": secs,
        }

    # 2. Negation / exclusion detection ONLY when close/tab/window closure is present
    has_close_context = bool(re.search(r"\b(close|shut|tabs?|windows?)\b", lower))
    excl_match = re.search(
        r"(?:except|but\s+keep|don't\s+close|do\s+not\s+close|(?:close|shut).{0,30}?\bkeep)\s+['\"]?([^'\"]+)['\"]?",
        text,
        re.IGNORECASE,
    ) if has_close_context else None
    exclude_target = excl_match.group(1).strip() if excl_match else ""
    if exclude_target:
        # Clean trailing words like "tab" or "window" for substring matching
        exclude_clean = re.sub(r"\b(tab|window|open)\b", "", exclude_target, flags=re.IGNORECASE).strip()
        return {
            "intent": "close_except",
            "exclude_title": exclude_clean or exclude_target,
        }

    # 3. Direct tab close intent
    close_tab_match = re.search(r"close\s+(?:the\s+)?['\"]?([^'\"]+?)['\"]?\s+tab\b", text, re.IGNORECASE)
    if close_tab_match:
        target = close_tab_match.group(1).strip()
        return {"intent": "close_matching", "target_title": target}

    return {"intent": "general", "raw_text": text}


def _get_active_window_title(agent: Any = None) -> str:
    if agent and hasattr(agent, "get_active_window"):
        try:
            return str(agent.get_active_window())
        except Exception:
            pass
    if os.name != "nt" and shutil.which("xdotool"):
        try:
            res = subprocess.run(["xdotool", "getactivewindow", "getwindowname"], capture_output=True, text=True, timeout=2)
            if res.returncode == 0:
                return res.stdout.strip()
        except Exception:
            pass
    return ""


def _send_hotkey(agent: Any, keys: str) -> None:
    if agent and hasattr(agent, "press_hotkey"):
        agent.press_hotkey(keys)
        return
    try:
        import pyautogui
        parts = [k.strip().lower() for k in keys.split("+") if k.strip()]
        pyautogui.hotkey(*parts)
    except Exception:
        pass


def manage_browser_tab(
    action: str,
    target_title: str = "",
    exclude_title: str = "",
    agent: Any = None,
    max_tabs_scan: int = 12,
) -> dict[str, Any]:
    """Safely focuses or closes browser tabs by verifying active title BEFORE sending Ctrl+W."""
    act = (action or "").strip().lower()
    target_l = (target_title or "").strip().lower()
    exclude_l = (exclude_title or "").strip().lower()

    if act == "new_tab":
        _send_hotkey(agent, "ctrl+t")
        return {"status": "success", "action": "new_tab"}
    if act == "reload":
        _send_hotkey(agent, "ctrl+r")
        return {"status": "success", "action": "reload"}

    # Ensure browser focus if requested
    if agent and hasattr(agent, "switch_window"):
        current = _get_active_window_title(agent).lower()
        if not any(b in current for b in ("firefox", "chrome", "chromium", "brave", "edge", "browser")):
            for candidate in ("firefox", "chrome", "chromium", "brave", "edge"):
                res = str(agent.switch_window(candidate))
                if "focused" in res.lower() or "switched" in res.lower():
                    time.sleep(0.15)
                    break

    closed_tabs: list[str] = []
    preserved_tabs: list[str] = []
    seen_titles: list[str] = []

    browser_tokens = ("firefox", "chrome", "chromium", "brave", "edge", "safari", "opera", "vivaldi", "browser")
    for step in range(max(1, min(int(max_tabs_scan), 25))):
        title = _get_active_window_title(agent)
        title_l = title.lower()

        if act in {"close_matching", "close_except"} and not any(b in title_l for b in browser_tokens):
            return {
                "status": "error",
                "action": act,
                "message": f"Aborted {act}: active window '{title}' is not a recognized browser window.",
                "closed_tabs": closed_tabs,
                "preserved_tabs": preserved_tabs,
            }

        if act == "focus_matching":
            if target_l and target_l in title_l and (not exclude_l or exclude_l not in title_l):
                return {"status": "success", "action": "focus_matching", "focused_title": title}
            if title in seen_titles and step > 0:
                break
            seen_titles.append(title)
            _send_hotkey(agent, "ctrl+tab")
            time.sleep(0.15)

        elif act == "close_matching":
            # Safety rule: NEVER close if exclude_title matches!
            if exclude_l and exclude_l in title_l:
                preserved_tabs.append(title)
                _send_hotkey(agent, "ctrl+tab")
                time.sleep(0.15)
                continue
            if target_l and target_l in title_l:
                _send_hotkey(agent, "ctrl+w")
                closed_tabs.append(title)
                return {
                    "status": "success",
                    "action": "close_matching",
                    "closed_tabs": closed_tabs,
                    "preserved_tabs": preserved_tabs,
                }
            if title in seen_titles and step > 0:
                break
            seen_titles.append(title)
            _send_hotkey(agent, "ctrl+tab")
            time.sleep(0.15)

        elif act == "close_except":
            if not exclude_l:
                return {"status": "error", "message": "exclude_title is required for 'close_except' safety."}
            if exclude_l in title_l:
                preserved_tabs.append(title)
                if step > 0 and title in seen_titles:
                    break
                seen_titles.append(title)
                _send_hotkey(agent, "ctrl+tab")
                time.sleep(0.15)
            else:
                _send_hotkey(agent, "ctrl+w")
                closed_tabs.append(title)
                time.sleep(0.15)
        else:
            return {"status": "error", "message": f"Unknown tab action '{action}'."}

    return {
        "status": "completed",
        "action": act,
        "closed_tabs": closed_tabs,
        "preserved_tabs": preserved_tabs,
        "note": f"Scanned {len(seen_titles) or 1} tabs safely without harming excluded targets.",
    }


def seek_media_timestamp(timestamp_or_offset: str, player_name: str = "", agent: Any = None) -> dict[str, Any]:
    """Seeks media playback deterministically to an exact timestamp (e.g. '23:00') or relative offset ('+30s')."""
    try:
        is_relative, secs = parse_timestamp_seconds(timestamp_or_offset)
    except ValueError as e:
        return {"status": "error", "message": str(e)}

    # 1. Linux MPRIS D-Bus via playerctl (works reliably even without foreground window focus!)
    if os.name != "nt" and shutil.which("playerctl"):
        try:
            players_res = subprocess.run(["playerctl", "-l"], capture_output=True, text=True, timeout=2)
            players = [p.strip() for p in (players_res.stdout or "").splitlines() if p.strip()]
            chosen = ""
            if player_name:
                pn = player_name.strip().lower()
                chosen = next((p for p in players if pn in p.lower()), "")
            elif players:
                chosen = players[0]

            if chosen:
                pos_arg = f"{abs(secs):.1f}+" if (is_relative and secs >= 0) else (
                    f"{abs(secs):.1f}-" if is_relative else f"{secs:.1f}"
                )
                res = subprocess.run(
                    ["playerctl", "-p", chosen, "position", pos_arg],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                if res.returncode == 0:
                    return {
                        "status": "success",
                        "driver": "playerctl_mpris",
                        "player": chosen,
                        "seek_seconds": secs,
                        "is_relative": is_relative,
                        "message": f"Seeked '{chosen}' to {timestamp_or_offset} ({secs:.1f}s).",
                    }
        except Exception:
            pass

    # 2. GUI / Cross-Platform Focused Player Fallback (VLC Ctrl+T / MPV / Browser)
    if agent and hasattr(agent, "switch_window"):
        targets = [player_name] if player_name else ["vlc", "mpv", "showtime", "media player", "youtube", "firefox", "chrome"]
        for t in targets:
            if not t:
                continue
            sw = str(agent.switch_window(t))
            if "focused" in sw.lower() or "switched" in sw.lower():
                time.sleep(0.15)
                break

    active_title = _get_active_window_title(agent).lower()
    if "vlc" in active_title and not is_relative:
        # VLC Go to Time dialog (Ctrl+T) accepts HH:MM:SS or MM:SS
        hrs = int(secs // 3600)
        mins = int((secs % 3600) // 60)
        rem_s = int(secs % 60)
        clock_str = f"{hrs:02d}{mins:02d}{rem_s:02d}"
        _send_hotkey(agent, "ctrl+t")
        time.sleep(0.25)
        if agent and hasattr(agent, "type_keyboard"):
            agent.type_keyboard(clock_str, press_enter=True)
        return {
            "status": "success",
            "driver": "vlc_goto_time",
            "player": active_title,
            "seek_seconds": secs,
            "message": f"Sent VLC Go-to-Time jump to {hrs:02d}:{mins:02d}:{rem_s:02d}.",
        }

    # Relative step fallback (Right/Left arrows = 5s steps)
    if is_relative and agent and hasattr(agent, "press_key"):
        steps = max(1, min(20, int(round(abs(secs) / 5.0))))
        key = "right" if secs >= 0 else "left"
        for _ in range(steps):
            agent.press_key(key)
            time.sleep(0.03)
        return {
            "status": "success",
            "driver": "keyboard_step",
            "player": active_title or "active_window",
            "seek_seconds": secs,
            "steps": steps,
        }

    return {
        "status": "partial",
        "message": f"Parsed timestamp {secs:.1f}s cleanly, but no active MPRIS media player or VLC window was detected.",
        "seek_seconds": secs,
    }
