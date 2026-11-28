"""Network diagnostics for VICTOR.

Discovers IP addresses, network interfaces, and performs basic reachability
checks.  Pure standard library plus ``psutil``; no external dependencies.
"""

from __future__ import annotations

import socket
import subprocess
import platform
from typing import Any

import psutil


class NetworkUtils:
    """Host network diagnostics for VICTOR."""

    def get_local_ip(self) -> str:
        """Return the primary local IP address of the host."""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return f"Local IP address: {ip}, Sir."
        except Exception as exc:
            return f"Unable to determine local IP: {exc}, Sir."

    def get_hostname(self) -> str:
        """Return the host's network name."""
        return f"Hostname: {socket.gethostname()}, Sir."

    def get_network_interfaces(self) -> str:
        """List all network interfaces with their addresses."""
        lines: list[str] = ["Network interfaces:"]
        try:
            for name, addrs in psutil.net_if_addrs().items():
                lines.append(f"  {name}:")
                for addr in addrs:
                    family = str(addr.family).split(".")[-1] if hasattr(addr, "family") else "?"
                    lines.append(f"    {family}: {addr.address}")
                    if addr.netmask:
                        lines.append(f"      netmask: {addr.netmask}")
        except Exception as exc:
            lines.append(f"  Error enumerating interfaces: {exc}")
        return "\n".join(lines)

    def ping(self, host: str, count: int = 4) -> str:
        """Ping a host and return the results.

        Args:
            host: Hostname or IP address to ping.
            count: Number of echo requests to send.
        """
        target = host.strip()
        param = "-n" if platform.system().lower() == "windows" else "-c"
        cnt = max(1, min(int(count), 10))
        try:
            res = subprocess.run(
                ["ping", param, str(cnt), target],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode == 0:
                return f"Ping to {target} succeeded:\n{res.stdout}"
            return f"Ping to {target} failed:\n{res.stderr or res.stdout}"
        except subprocess.TimeoutExpired:
            return f"Ping to {target} timed out, Sir."
        except Exception as exc:
            return f"Ping error: {exc}, Sir."

    def get_public_ip(self) -> str:
        """Attempt to discover the public IP address via DNS."""
        try:
            import urllib.request
            req = urllib.request.Request(
                "https://api.ipify.org?format=text",
                headers={"User-Agent": "VICTOR/3.0"},
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                ip = resp.read().decode("utf-8").strip()
            return f"Public IP address: {ip}, Sir."
        except Exception as exc:
            return f"Unable to determine public IP: {exc}, Sir."

    def check_port(self, host: str, port: int, timeout: float = 3.0) -> str:
        """Check whether a TCP port is open on a host.

        Args:
            host: Hostname or IP address.
            port: TCP port number.
            timeout: Connection timeout in seconds.
        """
        try:
            p = max(1, min(int(port), 65535))
        except (TypeError, ValueError):
            return f"Invalid port number: {port}, Sir."
        try:
            with socket.create_connection((host, p), timeout=timeout) as sock:
                return f"Port {p} on {host} is OPEN, Sir."
        except (OSError, socket.timeout) as exc:
            return f"Port {p} on {host} is CLOSED or unreachable ({exc}), Sir."

    def get_connections(self) -> str:
        """List active network connections."""
        lines: list[str] = ["Active network connections:"]
        try:
            for conn in psutil.net_connections(kind="inet"):
                laddr = f"{conn.laddr.ip}:{conn.laddr.port}" if conn.laddr else "?"
                raddr = f"{conn.raddr.ip}:{conn.raddr.port}" if conn.raddr else "—"
                lines.append(f"  {conn.status:12} {laddr:25} -> {raddr}")
        except Exception as exc:
            lines.append(f"  Error reading connections: {exc}")
        return "\n".join(lines)


__all__ = ["NetworkUtils"]
