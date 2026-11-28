"""VICTOR AI - Native Model Context Protocol (MCP) Security Posture Server.

Exposes authorized defensive security auditing, File Integrity Monitoring (FIM),
loopback containment checks, and workspace secret hygiene over standard MCP stdio.
"""

from __future__ import annotations

import asyncio
import json

from mcp.server.mcpserver import MCPServer

from core.security_posture import SecurityPostureEngine


server = MCPServer(
    name="victor-security-posture",
    instructions="Authorized host defensive security auditing, integrity monitoring, and containment verification.",
    version="2.0.0",
)


def _engine() -> SecurityPostureEngine:
    return SecurityPostureEngine()


@server.tool()
def sec_audit_listening_ports() -> str:
    """Audit active listening sockets on the host to verify strict loopback isolation."""
    return json.dumps(_engine().audit_listening_ports())


@server.tool()
def sec_create_integrity_baseline() -> str:
    """Record SHA-256 baseline checksums for critical configuration and core safety files."""
    return json.dumps(_engine().create_integrity_baseline())


@server.tool()
def sec_verify_file_integrity() -> str:
    """Verify monitored files against stored SHA-256 baseline checksums to detect unexpected modifications."""
    return json.dumps(_engine().verify_file_integrity())


@server.tool()
def sec_scan_workspace_secrets(root_path: str = "") -> str:
    """Scan code and config directories for exposed secrets or private key headers."""
    return json.dumps(_engine().scan_workspace_secrets(root_path=root_path or None))


@server.tool()
def sec_audit_processes() -> str:
    """Inspect active host processes for zombies or high-CPU anomalies."""
    return json.dumps(_engine().audit_processes())


@server.tool()
def sec_generate_posture_report() -> str:
    """Run full defensive posture audit across sockets, file integrity, processes, and firewall."""
    return json.dumps(_engine().generate_posture_report())


def run_standalone() -> None:
    asyncio.run(server.run_stdio_async())


if __name__ == "__main__":
    run_standalone()
