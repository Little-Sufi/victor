"""Power management for VICTOR.

Controls shutdown, restart, sleep, lock, and session actions on the host.
These are destructive-ish operations and are intentionally guarded by
:mod:`core.safety` where applicable.
"""

from __future__ import annotations

import os
import platform
import subprocess
import ctypes


class PowerControl:
    """Host power and session manager for VICTOR."""

    def __init__(self) -> None:
        self.is_windows = platform.system() == "Windows"
        self.is_linux = platform.system() == "Linux"
        self.is_mac = platform.system() == "Darwin"

    # ------------------------------------------------------------------ #
    # Shutdown / restart
    # ------------------------------------------------------------------ #
    def shutdown(self, seconds: int = 60, force: bool = False) -> str:
        """Shut down the host computer after a delay.

        Args:
            seconds: Seconds to wait before shutdown (0 = immediate).
            force: Force close applications.
        """
        secs = max(0, int(seconds))
        if self.is_windows:
            flag = "/f" if force else ""
            cmd = ["shutdown", "/s", "/t", str(secs)]
            if force:
                cmd.append("/f")
            subprocess.Popen(cmd)
            return f"System will shut down in {secs} seconds, Sir."
        if self.is_linux or self.is_mac:
            cmd = ["shutdown", "-h", f"+{max(1, secs // 60)}"] if secs > 0 else ["shutdown", "-h", "now"]
            subprocess.Popen(cmd)
            return f"System will shut down in {secs} seconds, Sir."
        return "Shutdown not supported on this platform."

    def restart(self, seconds: int = 60, force: bool = False) -> str:
        """Restart the host computer after a delay."""
        secs = max(0, int(seconds))
        if self.is_windows:
            cmd = ["shutdown", "/r", "/t", str(secs)]
            if force:
                cmd.append("/f")
            subprocess.Popen(cmd)
            return f"System will restart in {secs} seconds, Sir."
        if self.is_linux or self.is_mac:
            cmd = ["shutdown", "-r", f"+{max(1, secs // 60)}"] if secs > 0 else ["shutdown", "-r", "now"]
            subprocess.Popen(cmd)
            return f"System will restart in {secs} seconds, Sir."
        return "Restart not supported on this platform."

    def cancel_shutdown(self) -> str:
        """Cancel a pending shutdown."""
        if self.is_windows:
            subprocess.Popen(["shutdown", "/a"])
            return "Pending shutdown cancelled, Sir."
        if self.is_linux or self.is_mac:
            subprocess.Popen(["shutdown", "-c"])
            return "Pending shutdown cancelled, Sir."
        return "Shutdown cancel not supported on this platform."

    # ------------------------------------------------------------------ #
    # Sleep / hibernate / lock
    # ------------------------------------------------------------------ #
    def sleep(self) -> str:
        """Put the host computer to sleep immediately."""
        if self.is_windows:
            ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
            return "System entering sleep, Sir."
        if self.is_mac:
            subprocess.Popen(["pmset", "sleepnow"])
            return "System entering sleep, Sir."
        if self.is_linux:
            try:
                subprocess.Popen(["systemctl", "suspend"])
                return "System entering sleep, Sir."
            except Exception:
                return "Sleep not available (no systemd), Sir."
        return "Sleep not supported on this platform."

    def hibernate(self) -> str:
        """Hibernate the host computer."""
        if self.is_windows:
            ctypes.windll.powrprof.SetSuspendState(1, 1, 0)
            return "System hibernating, Sir."
        if self.is_linux:
            try:
                subprocess.Popen(["systemctl", "hibernate"])
                return "System hibernating, Sir."
            except Exception:
                return "Hibernate not available, Sir."
        return "Hibernate not supported on this platform."

    def lock_workstation(self) -> str:
        """Lock the host workstation screen."""
        if self.is_windows:
            ctypes.windll.user32.LockWorkStation()
            return "Workstation locked, Sir."
        if self.is_mac:
            subprocess.Popen(["pmset", "displaysleepnow"])
            return "Display sleeping (Mac lock equivalent), Sir."
        if self.is_linux:
            for cmd in (["gnome-screensaver-command", "-l"], ["xdg-screensaver", "lock"]):
                try:
                    subprocess.Popen(cmd)
                    return "Screen locked, Sir."
                except Exception:
                    continue
            return "Could not lock screen on this Linux desktop, Sir."
        return "Lock not supported on this platform."

    # ------------------------------------------------------------------ #
    # Log off / sign out
    # ------------------------------------------------------------------ #
    def log_off(self) -> str:
        """Log off the current user session."""
        if self.is_windows:
            subprocess.Popen(["shutdown", "/l"])
            return "Logging off current session, Sir."
        return "Log off not supported on this platform."


__all__ = ["PowerControl"]
