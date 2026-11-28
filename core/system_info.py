"""Detailed host system information for VICTOR.

Gathers CPU, memory, disk, battery, sensor, boot, user, and platform
details using ``psutil`` and the standard library.  Designed for the
VICTOR executive briefing use case: accurate, fast, and spoken-word
friendly.
"""

from __future__ import annotations

import os
import platform
import datetime
from typing import Any

import psutil


class SystemInfo:
    """Read-only host system information collector."""

    def get_full_report(self) -> str:
        """Return a comprehensive VICTOR executive system status report."""
        lines: list[str] = []
        lines.append("══════════════════════════════════════════════════════════════════════")
        lines.append("              VICTOR — EXECUTIVE SYSTEM STATUS REPORT")
        lines.append("══════════════════════════════════════════════════════════════════════")
        lines.append("")

        # Platform
        lines.append("── PLATFORM ────────────────────────────────────────────────────────")
        lines.append(f"  OS:           {platform.system()} {platform.release()} ({platform.version()})")
        lines.append(f"  Machine:      {platform.machine()}")
        lines.append(f"  Processor:    {platform.processor() or 'unknown'}")
        lines.append(f"  Hostname:     {platform.node()}")
        lines.append(f"  Python:       {platform.python_version()}")
        lines.append("")

        # Boot / uptime
        boot_ts = datetime.datetime.fromtimestamp(psutil.boot_time(), tz=datetime.timezone.utc)
        now = datetime.datetime.now(datetime.timezone.utc)
        uptime = now - boot_ts
        hours, remainder = divmod(int(uptime.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        lines.append("── BOOT / UPTIME ───────────────────────────────────────────────────")
        lines.append(f"  Boot time:    {boot_ts.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        lines.append(f"  Uptime:       {hours}h {minutes}m {seconds}s")
        lines.append("")

        # CPU
        lines.append("── CPU ─────────────────────────────────────────────────────────────")
        lines.append(f"  Logical cores:   {psutil.cpu_count(logical=True)}")
        lines.append(f"  Physical cores:  {psutil.cpu_count(logical=False)}")
        cpu_percent = psutil.cpu_percent(interval=0.5, percpu=True)
        for i, pct in enumerate(cpu_percent):
            bar = "█" * int(pct / 5) + "░" * (20 - int(pct / 5))
            lines.append(f"  Core {i:2}: [{bar}] {pct:5.1f}%")
        lines.append(f"  Overall CPU:   {psutil.cpu_percent(interval=0.1):.1f}%")
        lines.append("")

        # Memory
        lines.append("── MEMORY ──────────────────────────────────────────────────────────")
        ram = psutil.virtual_memory()
        lines.append(f"  Total:        {round(ram.total / (1024 ** 3), 2)} GB")
        lines.append(f"  Available:    {round(ram.available / (1024 ** 3), 2)} GB")
        lines.append(f"  Used:         {round(ram.used / (1024 ** 3), 2)} GB ({ram.percent}%)")
        lines.append(f"  Free:         {round(ram.free / (1024 ** 3), 2)} GB")
        swap = psutil.swap_memory()
        lines.append(f"  Swap total:   {round(swap.total / (1024 ** 3), 2)} GB")
        lines.append(f"  Swap used:    {round(swap.used / (1024 ** 3), 2)} GB ({swap.percent}%)")
        lines.append("")

        # Disk
        lines.append("── DISK ────────────────────────────────────────────────────────────")
        for part in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except (OSError, PermissionError):
                continue
            lines.append(f"  {part.device} -> {part.mountpoint} ({part.fstype})")
            lines.append(f"    Total:  {round(usage.total / (1024 ** 3), 2)} GB")
            lines.append(f"    Used:   {round(usage.used / (1024 ** 3), 2)} GB ({usage.percent}%)")
            lines.append(f"    Free:   {round(usage.free / (1024 ** 3), 2)} GB")
        lines.append("")

        # Battery
        lines.append("── BATTERY / POWER ─────────────────────────────────────────────────")
        batt = psutil.sensors_battery()
        if batt:
            lines.append(f"  Charge:       {batt.percent}%")
            lines.append(f"  Plugged in:   {'Yes' if batt.power_plugged else 'No'}")
            if batt.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED):
                h, rem = divmod(batt.secsleft, 3600)
                m, _ = divmod(rem, 60)
                lines.append(f"  Time left:    {h}h {m}m")
        else:
            lines.append("  No battery detected (desktop / AC power).")
        lines.append("")

        # Users
        lines.append("── USERS / SESSIONS ────────────────────────────────────────────────")
        try:
            users = psutil.users()
            for user in users:
                lines.append(f"  {user.name} on {user.terminal or '?'} ({user.host or 'local'}) — {user.started}")
        except Exception:
            lines.append("  Unable to enumerate user sessions.")
        lines.append("")

        # Sensors (temperatures / fans)
        lines.append("── SENSORS ─────────────────────────────────────────────────────────")
        try:
            temps = psutil.sensors_temperatures()
            if temps:
                for chip, entries in temps.items():
                    for entry in entries:
                        lines.append(f"  {chip} / {entry.label or 'sensor'}: {entry.current}°C (high={entry.high}, crit={entry.critical})")
            else:
                lines.append("  No temperature sensors available.")
        except Exception:
            lines.append("  Temperature sensors not accessible on this platform.")
        lines.append("")

        # Load average (Unix-like)
        if hasattr(os, "getloadavg"):
            load1, load5, load15 = os.getloadavg()
            lines.append("── LOAD AVERAGE ────────────────────────────────────────────────────")
            lines.append(f"  1 min:  {load1:.2f}")
            lines.append(f"  5 min:  {load5:.2f}")
            lines.append(f"  15 min: {load15:.2f}")
            lines.append("")

        lines.append("══════════════════════════════════════════════════════════════════════")
        lines.append("              All cybernetic systems nominal and operating autonomously.")
        lines.append("══════════════════════════════════════════════════════════════════════")
        return "\n".join(lines)

    def get_cpu_summary(self) -> str:
        """Short spoken-word CPU summary."""
        pct = psutil.cpu_percent(interval=0.3)
        cores = psutil.cpu_count(logical=True)
        return f"CPU load is {pct:.1f}% across {cores} logical cores, Sir."

    def get_memory_summary(self) -> str:
        """Short spoken-word memory summary."""
        ram = psutil.virtual_memory()
        used_gb = round(ram.used / (1024 ** 3), 1)
        total_gb = round(ram.total / (1024 ** 3), 1)
        return f"Memory usage: {used_gb} GB of {total_gb} GB ({ram.percent}%), Sir."

    def get_disk_summary(self) -> str:
        """Short spoken-word disk summary for the primary drive."""
        try:
            usage = psutil.disk_usage(os.path.expanduser("~"))
            free_gb = round(usage.free / (1024 ** 3), 1)
            total_gb = round(usage.total / (1024 ** 3), 1)
            return f"Home drive: {free_gb} GB free of {total_gb} GB ({usage.percent}% used), Sir."
        except Exception:
            return "Unable to read disk usage, Sir."

    def get_battery_summary(self) -> str:
        """Short spoken-word battery summary."""
        batt = psutil.sensors_battery()
        if not batt:
            return "No battery detected; running on AC power, Sir."
        plugged = "charging" if batt.power_plugged else "not charging"
        return f"Battery at {batt.percent}%, {plugged}, Sir."

    def get_uptime_summary(self) -> str:
        """Short spoken-word uptime summary."""
        boot_ts = datetime.datetime.fromtimestamp(psutil.boot_time(), tz=datetime.timezone.utc)
        now = datetime.datetime.now(datetime.timezone.utc)
        uptime = now - boot_ts
        hours, remainder = divmod(int(uptime.total_seconds()), 3600)
        minutes, _ = divmod(remainder, 60)
        return f"System has been up for {hours} hours and {minutes} minutes, Sir."


__all__ = ["SystemInfo"]
