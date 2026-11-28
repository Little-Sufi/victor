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


@server.tool()
def cyber_recon_dns_ssl(target: str) -> str:
    """Resolve DNS records and inspect TLS/SSL certificates for an authorized security target."""
    from core.cyber_ops import CyberOpsEngine
    return json.dumps(CyberOpsEngine().recon_dns_ssl(target))


@server.tool()
def cyber_port_service_scan(host: str, ports: str = "") -> str:
    """Perform TCP port scan and service banner grabbing against an authorized host."""
    from core.cyber_ops import CyberOpsEngine
    p_list = [int(x.strip()) for x in ports.split(",") if x.strip().isdigit()] if ports.strip() else None
    return json.dumps(CyberOpsEngine().port_service_scan(host, ports=p_list))


@server.tool()
def cyber_http_security_audit(url: str) -> str:
    """Audit HTTP security headers and CORS configuration on an authorized web target."""
    from core.cyber_ops import CyberOpsEngine
    return json.dumps(CyberOpsEngine().http_security_audit(url))


@server.tool()
def cyber_web_exposure_probe(base_url: str) -> str:
    """Probe sensitive web endpoints using differential soft-404 suppression."""
    from core.cyber_ops import CyberOpsEngine
    return json.dumps(CyberOpsEngine().web_exposure_probe(base_url))


def run_standalone() -> None:
    asyncio.run(server.run_stdio_async())


if __name__ == "__main__":
    run_standalone()
