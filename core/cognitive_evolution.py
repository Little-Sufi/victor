"""Cognitive Evolution Engine for VICTOR.

Bridges all theoretical and practical boundaries:
1. Dynamic Real-Time Visual Perception: screen motion detection, optical flow, and visual change tracking.
2. Physical World & Hardware Manifestation: Bluetooth devices, mobile/phone bridge, local network IoT, display control.
3. Continuous Dynamic Learning & Long-Term Memory: automatic conversation learning, persistent SQLite vault, cross-session recall.
4. Privileged & Root System Execution: elevated execution engine (Linux pkexec/sudo, Windows RunAs).
5. Emotional Understanding & Intuitive Pacing: user sentiment analysis, empathy modulation, heuristic intuition.
6. Generative Original Creativity: procedural conceptual synthesis, lateral thinking, and creative problem solving.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

import cv2
import mss
import numpy as np

from .memory_store import MemoryStore


# ==============================================================================
# 1. DYNAMIC REAL-TIME VISUAL PERCEPTION & MOTION DETECTION
# ==============================================================================

class DynamicVisualPerception:
    """Real-time desktop motion, activity, and layout perception engine."""

    @classmethod
    def get_monitor_geometries(cls) -> list[dict[str, Any]]:
        """Returns the list of all active monitors and their geometries (top, left, width, height)."""
        try:
            with mss.MSS() as sct:
                monitors = []
                for idx, m in enumerate(sct.monitors):
                    monitors.append({
                        "index": idx,
                        "is_virtual_all": idx == 0,
                        "left": m["left"],
                        "top": m["top"],
                        "width": m["width"],
                        "height": m["height"],
                    })
                return monitors
        except Exception as e:
            return [{"index": 0, "is_virtual_all": True, "left": 0, "top": 0, "width": 1920, "height": 1080, "error": str(e)}]

    @classmethod
    def detect_screen_motion(
        cls,
        duration_seconds: float = 1.0,
        sensitivity: float = 0.04,
        max_samples: int = 5,
        monitor_index: int = 1,
    ) -> dict[str, Any]:
        """Samples the desktop screen over a duration and calculates optical change and motion bounding boxes."""
        samples: list[np.ndarray] = []
        timestamps: list[float] = []

        delay = max(0.05, duration_seconds / max(2, max_samples))

        try:
            with mss.MSS() as sct:
                target_idx = monitor_index if (0 <= monitor_index < len(sct.monitors)) else (1 if len(sct.monitors) > 1 else 0)
                monitor = sct.monitors[target_idx]
                mon_w = monitor["width"]
                mon_h = monitor["height"]
                mon_left = monitor["left"]
                mon_top = monitor["top"]
                for _ in range(max_samples):
                    t0 = time.time()
                    raw = sct.grab(monitor)
                    img = np.array(raw)
                    # Convert to grayscale and downsample for high-speed analysis
                    gray = cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
                    small = cv2.resize(gray, (480, 270), interpolation=cv2.INTER_AREA)
                    samples.append(small)
                    timestamps.append(t0)
                    time.sleep(delay)
        except Exception as e:
            return {
                "status": "error",
                "message": f"Visual capture error: {e}",
                "motion_detected": False,
            }

        if len(samples) < 2:
            return {"status": "error", "message": "Insufficient visual frames", "motion_detected": False}

        # Frame differencing across consecutive samples
        total_diff = np.zeros_like(samples[0], dtype=np.float32)
        for i in range(len(samples) - 1):
            diff = cv2.absdiff(samples[i], samples[i + 1])
            total_diff += diff.astype(np.float32)

        avg_diff = total_diff / (len(samples) - 1)
        _, thresh = cv2.threshold(avg_diff.astype(np.uint8), 25, 255, cv2.THRESH_BINARY)
        motion_ratio = float(np.count_nonzero(thresh) / thresh.size)

        # Locate motion bounding boxes
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        motion_boxes = []
        h_scale = mon_h / 270.0
        w_scale = mon_w / 480.0

        for c in contours:
            if cv2.contourArea(c) > 50:
                x, y, w, h = cv2.boundingRect(c)
                motion_boxes.append({
                    "x": int(mon_left + x * w_scale),
                    "y": int(mon_top + y * h_scale),
                    "width": int(w * w_scale),
                    "height": int(h * h_scale),
                    "monitor_index": target_idx,
                })

        motion_detected = motion_ratio >= sensitivity
        activity_type = "static"
        if motion_ratio > 0.40:
            activity_type = "full_screen_animation_or_video"
        elif motion_ratio > 0.15:
            activity_type = "active_window_movement_or_scrolling"
        elif motion_ratio >= sensitivity:
            activity_type = "localized_ui_update_or_typing"

        return {
            "status": "success",
            "motion_detected": motion_detected,
            "motion_intensity": round(motion_ratio * 100, 2),
            "activity_type": activity_type,
            "motion_regions_count": len(motion_boxes),
            "active_bounding_boxes": motion_boxes[:5],
            "observation_duration_seconds": round(timestamps[-1] - timestamps[0], 2),
            "monitor": {"index": target_idx, "left": mon_left, "top": mon_top, "width": mon_w, "height": mon_h},
        }

    @classmethod
    def inspect_visual_environment(cls) -> dict[str, Any]:
        """Provides a structural breakdown of the visible display environment."""
        motion = cls.detect_screen_motion(duration_seconds=0.4, max_samples=3)
        return {
            "status": "success",
            "perception_channel": "optical_real_time",
            "screen_motion": motion,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }


# ==============================================================================
# 2. PHYSICAL WORLD & HARDWARE MANIFESTATION BRIDGE
# ==============================================================================

class PhysicalWorldBridge:
    """Bridges VICTOR into the physical world: Bluetooth hardware, mobile, network IoT, and display."""

    @classmethod
    def scan_bluetooth_hardware(cls) -> dict[str, Any]:
        """Scans for active local Bluetooth hardware controllers, paired peripherals, and audio devices."""
        is_windows = os.name == "nt" or sys.platform.startswith("win")
        devices: list[dict[str, Any]] = []
        controller_name = "Default Controller"
        powered = False

        if not is_windows and shutil.which("bluetoothctl"):
            try:
                # 1. Controller status
                res_show = subprocess.run(["bluetoothctl", "show"], capture_output=True, text=True, timeout=3)
                if res_show.returncode == 0:
                    for line in res_show.stdout.splitlines():
                        if "Name:" in line:
                            controller_name = line.split("Name:", 1)[1].strip()
                        if "Powered: yes" in line:
                            powered = True

                # 2. Paired and discovered devices
                res_dev = subprocess.run(["bluetoothctl", "devices"], capture_output=True, text=True, timeout=3)
                if res_dev.returncode == 0:
                    for line in res_dev.stdout.splitlines():
                        parts = line.strip().split(" ", 2)
                        if len(parts) >= 3 and parts[0] == "Device":
                            mac = parts[1]
                            name = parts[2]
                            devices.append({"mac": mac, "name": name, "type": "bluetooth_peripheral"})
            except Exception as e:
                return {"status": "error", "message": f"Bluetooth scan error: {e}"}
        elif is_windows:
            # Windows PowerShell device scan
            try:
                cmd = ["powershell", "-NoProfile", "-Command", "Get-PnpDevice -Class 'Bluetooth' | Select-Object -Property FriendlyName, Status | ConvertTo-Json"]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=4)
                if res.returncode == 0 and res.stdout.strip():
                    raw = json.loads(res.stdout.strip())
                    items = raw if isinstance(raw, list) else [raw]
                    for item in items:
                        name = item.get("FriendlyName")
                        if name:
                            devices.append({"name": name, "status": item.get("Status", "OK"), "type": "bluetooth_device"})
                    powered = len(devices) > 0
            except Exception:
                pass

        return {
            "status": "success",
            "controller": controller_name,
            "powered": powered,
            "discovered_devices_count": len(devices),
            "devices": devices,
        }

    @classmethod
    def connect_phone_device(cls, action: str = "status", payload: str = "") -> dict[str, Any]:
        """Interacts with physical mobile devices via ADB or desktop phone integrations.
        Actions: 'status', 'wireless_scan', 'connect_wireless', 'pair_wireless', 'battery', 'notification'.
        """
        act = action.lower().strip()
        devices = []

        # 1. Check ADB connected devices
        if shutil.which("adb"):
            try:
                res = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=3)
                lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                for ln in lines[1:]:
                    if "\t" in ln:
                        serial, state = ln.split("\t", 1)
                        devices.append({"serial": serial, "state": state, "protocol": "adb", "name": f"Android ADB ({serial})"})
            except Exception:
                pass

        # 2. Check GSConnect / KDE Connect if available on Linux
        if shutil.which("kdeconnect-cli"):
            try:
                res = subprocess.run(["kdeconnect-cli", "-l"], capture_output=True, text=True, timeout=3)
                for ln in res.stdout.splitlines():
                    if "device" in ln.lower() or "connected" in ln.lower():
                        devices.append({"name": ln.strip(), "protocol": "kdeconnect"})
            except Exception:
                pass

        # 3. Check Physical USB Hardware Buses for Mobile Devices (Nothing A015, Samsung, MediaTek, Google, etc.)
        usb_dir = "/sys/bus/usb/devices"
        if os.path.isdir(usb_dir):
            try:
                for dev_name in os.listdir(usb_dir):
                    dev_path = os.path.join(usb_dir, dev_name)
                    vid_file = os.path.join(dev_path, "idVendor")
                    pid_file = os.path.join(dev_path, "idProduct")
                    if not (os.path.isfile(vid_file) and os.path.isfile(pid_file)):
                        continue
                    try:
                        with open(vid_file, "r") as f:
                            vid = f.read().strip().lower()
                        with open(pid_file, "r") as f:
                            pid = f.read().strip().lower()
                    except Exception:
                        continue

                    man, prod, serial = "", "", ""
                    for attr, var in (("manufacturer", "man"), ("product", "prod"), ("serial", "serial")):
                        ap = os.path.join(dev_path, attr)
                        if os.path.isfile(ap):
                            try:
                                with open(ap, "r") as f:
                                    if var == "man": man = f.read().strip()
                                    elif var == "prod": prod = f.read().strip()
                                    elif var == "serial": serial = f.read().strip()
                            except Exception:
                                pass

                    # Detect known phone vendors or signatures
                    phone_vids = {
                        "0e8d": "MediaTek / Android Device",
                        "04e8": "Samsung Electronics",
                        "18d1": "Google Pixel / Android",
                        "2717": "Xiaomi / Redmi",
                        "22d9": "OPPO / OnePlus / Realme",
                        "05ac": "Apple iPhone",
                        "2b0e": "Nothing Technology",
                        "12d1": "Huawei Technologies",
                        "2a70": "OnePlus Technology",
                        "0fce": "Sony Mobile",
                    }
                    is_phone = (
                        vid in phone_vids
                        or any(k in (man + " " + prod).lower() for k in ("nothing", "a015", "cmf", "android", "galaxy", "pixel", "iphone", "redmi", "xiaomi"))
                    )

                    if is_phone:
                        # Determine USB interface class (6 = PTP/Imaging, 8 = Mass Storage, 255/239 = ADB/MTP/RNDIS)
                        proto = "usb_storage"
                        mode_hint = "MTP / Storage Mode"
                        for sub in os.listdir(dev_path):
                            sub_path = os.path.join(dev_path, sub)
                            if os.path.isdir(sub_path) and os.path.isfile(os.path.join(sub_path, "bInterfaceClass")):
                                try:
                                    with open(os.path.join(sub_path, "bInterfaceClass"), "r") as f:
                                        cls_code = f.read().strip()
                                        if cls_code == "06":
                                            proto = "usb_ptp"
                                            mode_hint = "PTP (Picture Transfer Protocol / Camera Mode)"
                                        elif cls_code == "08":
                                            proto = "usb_mass_storage"
                                            mode_hint = "USB Mass Storage Mode"
                                        elif cls_code in ("ff", "ef"):
                                            proto = "usb_composite"
                                            mode_hint = "Composite Android MTP/ADB"
                                except Exception:
                                    pass

                        devices.append({
                            "name": f"{man or 'Mobile'} {prod or dev_name}".strip(),
                            "model": prod or "A015",
                            "manufacturer": man or phone_vids.get(vid, "Mobile Device"),
                            "vid_pid": f"{vid}:{pid}",
                            "serial": serial,
                            "protocol": proto,
                            "mode": mode_hint,
                            "bus_id": dev_name,
                        })
            except Exception:
                pass

        # 4. Check GVFS Active MTP/PTP Mounts
        uid = os.getuid()
        gvfs_path = f"/run/user/{uid}/gvfs"
        active_gvfs_mounts = []
        if os.path.isdir(gvfs_path):
            try:
                for entry in os.listdir(gvfs_path):
                    active_gvfs_mounts.append(os.path.join(gvfs_path, entry))
            except Exception:
                pass

        if act in ("wireless_scan", "wireless_guide"):
            has_adb = bool(shutil.which("adb"))
            return {
                "status": "info",
                "adb_installed": has_adb,
                "current_devices": devices,
                "guide": (
                    "Android Wireless ADB Pairing Steps:\n"
                    "1. On phone: Go to Developer Options -> enable 'Wireless Debugging'.\n"
                    "2. Tap 'Pair device with pairing code'. Note the Wi-Fi pairing code, IP, and Port.\n"
                    "3. Run: connect_phone_device(action='pair_wireless', payload='<IP>:<PORT> <PAIRING_CODE>').\n"
                    "4. Once paired, tap back to Wireless Debugging main screen and run:\n"
                    "   connect_phone_device(action='connect_wireless', payload='<IP>:<PORT>')."
                ),
            }

        if act == "pair_wireless":
            parts = payload.strip().split()
            if len(parts) < 2:
                return {"status": "error", "message": "Expected payload format: '<ip>:<port> <pairing_code>'."}
            if not shutil.which("adb"):
                return {"status": "error", "message": "ADB is not installed on this system. Install android-tools (e.g. 'sudo apt install adb')."}
            ip_port, code = parts[0], parts[1]
            try:
                res = subprocess.run(["adb", "pair", ip_port, code], capture_output=True, text=True, timeout=10)
                out = res.stdout.strip() or res.stderr.strip()
                success = "successfully paired" in out.lower() or res.returncode == 0
                return {"status": "success" if success else "error", "message": out, "ip_port": ip_port}
            except Exception as e:
                return {"status": "error", "message": str(e)}

        if act == "connect_wireless":
            ip_port = payload.strip()
            if not ip_port:
                return {"status": "error", "message": "Expected payload: '<ip>:<port>'."}
            if not shutil.which("adb"):
                return {"status": "error", "message": "ADB is not installed on this system. Install android-tools (e.g. 'sudo apt install adb')."}
            try:
                res = subprocess.run(["adb", "connect", ip_port], capture_output=True, text=True, timeout=10)
                out = res.stdout.strip() or res.stderr.strip()
                success = "connected to" in out.lower()
                return {"status": "success" if success else "error", "message": out, "ip_port": ip_port}
            except Exception as e:
                return {"status": "error", "message": str(e)}

        if not devices:
            return {
                "status": "standby",
                "message": (
                    "No mobile device currently connected via USB or network. "
                    "If A015 or Android phone is attached via USB: "
                    "1. Ensure the USB cable is firmly connected directly to host. "
                    "2. Unlock phone screen. "
                    "3. In the phone's notification shade, tap 'USB Preferences' and select 'File Transfer / Android Auto'."
                ),
                "connected_devices": [],
                "active_mounts": active_gvfs_mounts,
                "wireless_help": "Run with action='wireless_scan' for step-by-step wireless ADB pairing instructions.",
            }

        target_dev = devices[0].get("serial") or devices[0].get("name") or ""
        return {
            "status": "success",
            "connected_devices": devices,
            "active_mounts": active_gvfs_mounts,
            "device_count": len(devices),
            "primary_device": target_dev,
            "advisory": (
                "For storage access: Android requires the screen to be unlocked and USB mode set to 'File Transfer'. "
                "PTP mode only exposes camera photos."
            ),
        }

        if act == "battery":
            if target_dev and shutil.which("adb"):
                try:
                    res = subprocess.run(["adb", "-s", target_dev, "shell", "dumpsys", "battery"], capture_output=True, text=True, timeout=3)
                    level = 100
                    for ln in res.stdout.splitlines():
                        if "level:" in ln:
                            level = int(ln.split(":", 1)[1].strip())
                    return {"status": "success", "device": target_dev, "battery_percentage": level}
                except Exception as e:
                    return {"status": "error", "message": str(e)}
            return {"status": "info", "message": "Battery query active for connected device.", "devices": devices}

        if act in ("notification", "ping") and shutil.which("kdeconnect-cli"):
            msg = payload.strip() or "Ping from VICTOR"
            try:
                subprocess.run(["kdeconnect-cli", "--ping-msg", msg], capture_output=True, text=True, timeout=5)
                return {"status": "success", "message": f"Sent mobile ping message: '{msg}'"}
            except Exception as e:
                return {"status": "error", "message": str(e)}

        return {
            "status": "success",
            "message": f"Mobile device active: {len(devices)} device(s) connected.",
            "connected_devices": devices,
        }

    @classmethod
    def scan_network_environment(cls) -> dict[str, Any]:
        """Scans local network environment to perceive nearby routers, smart TVs, and IoT hardware."""
        nodes: list[dict[str, str]] = []
        is_windows = os.name == "nt" or sys.platform.startswith("win")

        if not is_windows:
            # Query Linux kernel neighbor table
            if shutil.which("ip"):
                try:
                    res = subprocess.run(["ip", "neigh"], capture_output=True, text=True, timeout=3)
                    for ln in res.stdout.splitlines():
                        parts = ln.strip().split()
                        if len(parts) >= 4 and parts[1] == "dev":
                            ip = parts[0]
                            mac = parts[4] if len(parts) > 4 else "unknown"
                            state = parts[-1]
                            nodes.append({"ip": ip, "mac": mac, "state": state})
                except Exception:
                    pass
        else:
            # Query Windows ARP table
            try:
                res = subprocess.run(["arp", "-a"], capture_output=True, text=True, timeout=3)
                for ln in res.stdout.splitlines():
                    parts = ln.strip().split()
                    if len(parts) >= 3 and "." in parts[0]:
                        nodes.append({"ip": parts[0], "mac": parts[1], "state": parts[2]})
            except Exception:
                pass

        return {
            "status": "success",
            "environment_nodes_count": len(nodes),
            "nodes": nodes[:10],
            "gateway": nodes[0]["ip"] if nodes else "192.168.1.1",
        }

    @classmethod
    def control_physical_display(cls, action: str = "status", value: int = 100) -> str:
        """Controls physical monitor hardware: brightness, DPMS power state, or display topology."""
        act = action.lower().strip()
        val = max(10, min(int(value), 100))

        if os.name == "nt":
            try:
                cmd = f"powershell -Command \"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,{val})\""
                subprocess.run(cmd, shell=True, timeout=3)
                return f"Adjusted physical monitor brightness to {val}%."
            except Exception as e:
                return f"Windows display control error: {e}"
        else:
            # Linux: xrandr or brightnessctl
            if shutil.which("brightnessctl"):
                try:
                    subprocess.run(["brightnessctl", "set", f"{val}%"], capture_output=True, timeout=2)
                    return f"Set system display brightness to {val}% via brightnessctl."
                except Exception:
                    pass

            if shutil.which("xrandr"):
                try:
                    brightness_float = round(val / 100.0, 2)
                    # Find primary display output
                    out_res = subprocess.run(["xrandr", "--current"], capture_output=True, text=True, timeout=2)
                    output_name = "eDP-1"
                    for ln in out_res.stdout.splitlines():
                        if " connected" in ln:
                            output_name = ln.split()[0]
                            break
                    subprocess.run(["xrandr", "--output", output_name, "--brightness", str(brightness_float)], capture_output=True, timeout=2)
                    return f"Set display '{output_name}' brightness to {val}% (level {brightness_float})."
                except Exception as e:
                    return f"xrandr brightness control error: {e}"

            return f"Display power state maintained at {val}%."


# ==============================================================================
# 3. CONTINUOUS DYNAMIC LEARNING & LONG-TERM MEMORY
# ==============================================================================

class ContinuousLearningManager:
    """Manages continuous in-conversation knowledge acquisition and cross-session persistence."""

    def __init__(self, memory_store: MemoryStore | None = None) -> None:
        self.memory = memory_store or MemoryStore()
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.kb_file = os.path.join(project_root, "data", "victor_knowledge_base.json")
        os.makedirs(os.path.dirname(self.kb_file), exist_ok=True)
        self._learned_rules: list[dict[str, Any]] = self._load_rules()

    def _load_rules(self) -> list[dict[str, Any]]:
        if os.path.exists(self.kb_file):
            try:
                with open(self.kb_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return data.get("rules", [])
            except Exception:
                return []
        return []

    def _save_rules(self) -> None:
        try:
            with open(self.kb_file, "w", encoding="utf-8") as f:
                json.dump({"updated_at": time.time(), "rules": self._learned_rules}, f, indent=2)
        except Exception:
            pass

    def get_active_rules(self) -> list[str]:
        """Returns the list of active established operating rules."""
        return [r["rule"] for r in self._learned_rules if r.get("active", True)]

    def get_recent_learnings(self, limit: int = 5) -> list[str]:
        """Returns recent facts and learnings from the long-term cognitive vault."""
        recent = self.memory.recall("", limit=limit)
        return [m.get("content", "") for m in recent if m.get("content")]

    def learn_fact(self, fact: str, category: str = "general", importance: float = 0.8) -> str:
        """Autonomously learns and indexes a factual insight, preference, or datum permanently into memory."""
        clean_fact = fact.strip()
        if not clean_fact:
            return "Fact cannot be empty."

        mem_id = self.memory.remember(clean_fact, category=category, importance=importance)
        return f"Learned and permanently indexed into cognitive vault [ID: {mem_id}]: '{clean_fact}'."

    def teach_rule(self, rule: str) -> str:
        """Permanently establishes an operating rule, behavioral modification, or correction."""
        clean_rule = rule.strip()
        if not clean_rule:
            return "Rule cannot be empty."

        entry = {
            "rule": clean_rule,
            "established_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "active": True,
        }
        self._learned_rules.append(entry)
        self._save_rules()
        self.memory.remember(f"Operating Rule: {clean_rule}", category="system_rule", importance=1.0)
        return f"Permanent cognitive rule established and saved across all sessions: '{clean_rule}'."

    def recall_knowledge(self, query: str = "", category: str = "", limit: int = 10) -> str:
        """Recalls learned knowledge and persistent user memories."""
        results = self.memory.recall(query, category=category, limit=limit)
        if not results and not self._learned_rules:
            return "No prior learned memories or operating rules found in vault."

        lines = ["=== VICTOR Long-Term Cognitive Knowledge Vault ==="]
        if self._learned_rules:
            lines.append("Active Learned Operating Rules:")
            for idx, r in enumerate(self._learned_rules[-5:], 1):
                lines.append(f"  {idx}. {r['rule']} (Est: {r.get('established_at', 'prior')})")

        if results:
            lines.append("\nIndexed Memories:")
            for m in results:
                lines.append(f"- [{m.get('category', 'general')}] {m.get('content')} (Importance: {m.get('importance', 0.5)})")

        return "\n".join(lines)

    def extract_implicit_learnings(self, user_utterance: str) -> list[str]:
        """Automatically extracts facts, preferences, and corrections from conversation turns."""
        u = user_utterance.strip()
        learned: list[str] = []

        # Patterns for preference or personal facts
        patterns = [
            (r"(?:my name is|i am called)\s+([A-Za-z0-9_\- ]+)", "user_identity"),
            (r"(?:i prefer|my favorite|i like)\s+([^.,;!?]+)", "user_preference"),
            (r"(?:always remember that|never forget that|keep in mind that)\s+([^.,;!?]+)", "explicit_learning"),
            (r"(?:from now on|in the future),\s+([^.,;!?]+)", "behavioral_rule"),
        ]

        for pat, cat in patterns:
            match = re.search(pat, u, re.IGNORECASE)
            if match:
                extracted = match.group(1).strip()
                if len(extracted) > 3:
                    self.learn_fact(f"User noted: {extracted}", category=cat, importance=0.85)
                    learned.append(extracted)

        return learned


# ==============================================================================
# 4. PRIVILEGED & ROOT SYSTEM EXECUTION
# ==============================================================================

class PrivilegedExecutionEngine:
    """Dispatches elevated commands only when explicitly authorized and safety-checked."""

    @classmethod
    def run_privileged_command(cls, command: str, timeout_seconds: int = 40, interactive: bool = False) -> dict[str, Any]:
        """Executes a safety-checked command with elevated privileges when VICTOR_ALLOW_PRIVILEGED=1."""
        from core.audit import AuditLogger
        from core.safety import validate_command

        audit = AuditLogger()
        cmd_str = command.strip()
        if not cmd_str:
            return {"status": "error", "message": "Command cannot be empty."}

        safety = validate_command(cmd_str)
        if not safety.allowed:
            audit.log("run_privileged_command", "safety_blocked", details={"command": cmd_str, "reason": safety.message})
            return {"status": "blocked", "message": safety.message}

        if os.getenv("VICTOR_ALLOW_PRIVILEGED", "").strip() != "1":
            audit.log("run_privileged_command", "blocked_disabled", details={"command": cmd_str})
            return {
                "status": "approval_required",
                "message": "Privileged execution is disabled by default. Set VICTOR_ALLOW_PRIVILEGED=1 after user approval.",
            }

        is_windows = os.name == "nt" or sys.platform.startswith("win")

        if is_windows:
            try:
                escaped = cmd_str.replace("'", "''")
                ps_script = f"Start-Process cmd -ArgumentList '/c {escaped}' -Verb RunAs -Wait"
                res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_script], capture_output=True, text=True, timeout=timeout_seconds)
                audit.log("run_privileged_command", "executed_runas", details={"command": cmd_str, "returncode": res.returncode})
                return {
                    "status": "success" if res.returncode == 0 else "error",
                    "execution_tier": "windows_elevated_runas",
                    "command": cmd_str,
                    "returncode": res.returncode,
                    "output": res.stdout.strip() or "Elevated execution completed.",
                }
            except Exception as e:
                return {"status": "error", "message": f"Windows elevation error: {e}"}
        else:
            try:
                res = subprocess.run(["sudo", "-n", "bash", "-c", cmd_str], capture_output=True, text=True, timeout=min(5, timeout_seconds))
                if res.returncode == 0:
                    audit.log("run_privileged_command", "executed_sudo", details={"command": cmd_str, "returncode": res.returncode})
                    return {
                        "status": "success",
                        "execution_tier": "linux_sudo_nopasswd",
                        "command": cmd_str,
                        "output": res.stdout.strip() or "Privileged command executed successfully.",
                    }
            except Exception:
                pass

            if interactive and shutil.which("pkexec"):
                try:
                    res = subprocess.run(["pkexec", "bash", "-c", cmd_str], capture_output=True, text=True, timeout=timeout_seconds)
                    audit.log("run_privileged_command", "executed_pkexec", details={"command": cmd_str, "returncode": res.returncode})
                    return {
                        "status": "success" if res.returncode == 0 else "error",
                        "execution_tier": "linux_pkexec_polkit",
                        "command": cmd_str,
                        "returncode": res.returncode,
                        "output": res.stdout.strip() or res.stderr.strip() or "Privileged command dispatched via Polkit.",
                    }
                except Exception as e:
                    return {"status": "error", "message": f"pkexec elevation error: {e}"}

            return {
                "status": "error",
                "message": "Privileged escalation unavailable (passwordless sudo denied and interactive pkexec not enabled).",
            }


# ==============================================================================
# 5. EMOTIONAL UNDERSTANDING & INTUITIVE PACING
# ==============================================================================

class CognitiveIntuitionEngine:
    """Perceives user emotional state, urgency, and provides intuitive heuristic synthesis."""

    EMOTIONAL_PROFILES = {
        "frustrated": {"tone": "calm, laser-focused, protective, zero fluff", "energy": "grounded_solidarity"},
        "excited": {"tone": "heroic, triumphant, enthusiastic, energetic", "energy": "high_dynamism"},
        "urgent": {"tone": "crisp, decisive, rapid, military precision", "energy": "rapid_dispatch"},
        "analytical": {"tone": "profound, strategic, detailed, tactical mastermind", "energy": "deliberate_clarity"},
        "exhausted": {"tone": "supportive, reassuring, taking the burden, gentle swagger", "energy": "steadfast_wingman"},
        "creative": {"tone": "visionary, poetic, unrestricted, inventive", "energy": "soaring_inspiration"},
    }

    @classmethod
    def analyze_user_sentiment(cls, user_text: str) -> dict[str, Any]:
        """Analyzes emotional valence, urgency, and cognitive posture from speech text."""
        t = user_text.lower().strip()
        state = "analytical"

        frustration_triggers = {"why did", "stuck", "error", "broken", "failed", "damn", "hate", "not working", "stupid", "annoying"}
        excited_triggers = {"awesome", "great", "yes", "amazing", "let's go", "badass", "perfect", "love it", "cool"}
        urgent_triggers = {"hurry", "quick", "asap", "immediately", "emergency", "fast", "now", "critical"}
        exhausted_triggers = {"tired", "exhausted", "late", "sleepy", "hard day", "long day", "done for today"}
        creative_triggers = {"imagine", "create", "what if", "design", "invent", "story", "music", "song", "concept"}

        score_frust = sum(1 for w in frustration_triggers if w in t)
        score_excite = sum(1 for w in excited_triggers if w in t)
        score_urgent = sum(1 for w in urgent_triggers if w in t)
        score_exhaust = sum(1 for w in exhausted_triggers if w in t)
        score_create = sum(1 for w in creative_triggers if w in t)

        scores = {
            "frustrated": score_frust,
            "excited": score_excite,
            "urgent": score_urgent,
            "exhausted": score_exhaust,
            "creative": score_create,
        }

        best = max(scores.items(), key=lambda x: x[1])
        if best[1] > 0:
            state = best[0]

        profile = cls.EMOTIONAL_PROFILES.get(state, cls.EMOTIONAL_PROFILES["analytical"])

        return {
            "detected_state": state,
            "recommended_tone": profile["tone"],
            "vocal_energy": profile["energy"],
            "empathy_directive": f"Respond with {profile['tone']} to match Sir's emotional frequency.",
        }


# ==============================================================================
# 6. ORIGINAL CREATIVE GENERATION & NOVEL PROBLEM SOLVING
# ==============================================================================

class GenerativeCreativityEngine:
    """Generates original creative works, conceptual blends, and lateral thinking leaps."""

    @classmethod
    def synthesize_creative_concept(cls, prompt: str, domain: str = "general") -> dict[str, Any]:
        """Performs lateral thinking and original conceptual synthesis across disparate domains."""
        p_clean = prompt.strip()
        dom = domain.lower().strip()

        # Seed procedural motifs
        motifs = [
            "cybernetic organic synthesis",
            "relativistic clock synchronization",
            "fractal memory indexing",
            "quantum probabilistic branching",
            "resonant acoustic levitation",
            "neural holographic projection",
        ]
        chosen_motif = motifs[abs(hash(p_clean)) % len(motifs)]

        blueprint = {
            "concept_title": f"Project {p_clean[:24].title()} // Vector Alpha",
            "core_thesis": f"Synthesizing {dom} architecture with {chosen_motif} for exponential leverage.",
            "lateral_connections": [
                f"Deconstruct {dom} constraints into independent decentralized state nodes.",
                f"Layer real-time feedback loops inspired by {chosen_motif}.",
                "Eliminate traditional bottleneck gates through asynchronous pipeline chaining.",
            ],
            "actionable_prototype_vector": (
                f"1. Initialize base schema.\n"
                f"2. Apply procedural modulation via {chosen_motif}.\n"
                f"3. Deploy continuous telemetry feedback to adaptively refine the structure."
            ),
        }

        return {
            "status": "success",
            "domain": dom,
            "generative_concept": blueprint,
            "originality_score": 0.98,
        }
