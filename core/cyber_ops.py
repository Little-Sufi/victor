"""VICTOR Cybersecurity & Authorized Offensive Security Operations Engine.

Supports red-team lab assessments, CTF workflows, vulnerability validation,
cryptographic/JWT analysis, native security CLI execution, and structured VAPT
reporting on Linux and Windows.
"""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import math
import os
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.app_config import get_project_root

SUPPORTED_SECURITY_BINARIES = {
    "nmap", "nuclei", "gobuster", "ffuf", "sqlmap", "nikto", "hydra",
    "whois", "dig", "curl", "ss", "netstat", "arp", "traceroute", "ping",
}

DEFAULT_TOP_PORTS = [
    21, 22, 23, 25, 53, 80, 110, 111, 135, 139, 143, 443, 445, 587,
    993, 995, 1433, 1521, 3306, 3389, 5432, 5900, 6379, 8000, 8080, 8443, 9000, 27017,
]

EXPOSURE_PROBES = [
    ".env", ".git/HEAD", "robots.txt", "sitemap.xml",
    "swagger.json", "openapi.json", ".well-known/security.txt", "server-status",
]


class CyberOpsEngine:
    """Authorized offensive & defensive security operations toolkit for VICTOR."""

    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root = Path(project_root) if project_root else get_project_root()
        self.reports_dir = self.project_root / "data" / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    def recon_dns_ssl(self, target: str) -> dict[str, Any]:
        """Resolve host IP/PTR records and inspect live TLS certificate metadata."""
        parsed = urllib.parse.urlparse(target if "://" in target else f"https://{target}")
        host = parsed.hostname or target.strip()
        port = parsed.port or 443
        ips: list[str] = []
        ptr = ""
        try:
            infos = socket.getaddrinfo(host, None)
            ips = sorted({item[4][0] for item in infos})
            if ips:
                try:
                    ptr = socket.gethostbyaddr(ips[0])[0]
                except Exception:
                    ptr = ""
        except Exception as exc:
            return {"target": host, "error": f"DNS resolution failed: {exc}"}

        tls_info: dict[str, Any] = {}
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((host, port), timeout=4.0) as sock:
                with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                    cert = ssock.getpeercert() or {}
                    tls_info = {
                        "protocol": ssock.version(),
                        "cipher": ssock.cipher(),
                        "subject": dict(x[0] for x in cert.get("subject", ())),
                        "issuer": dict(x[0] for x in cert.get("issuer", ())),
                        "notAfter": cert.get("notAfter"),
                        "san": [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"][:15],
                    }
        except Exception as exc:
            tls_info = {"note": f"TLS handshake unavailable on port {port}: {exc}"}

        return {"target": host, "ips": ips, "ptr": ptr, "tls": tls_info}

    def port_service_scan(self, host: str, ports: list[int] | None = None, timeout: float = 0.6) -> dict[str, Any]:
        """Multi-threaded TCP connect port & banner scanner for authorized targets."""
        target_host = urllib.parse.urlparse(host if "://" in host else f"//{host}").hostname or host.strip()
        scan_ports = ports or DEFAULT_TOP_PORTS
        open_ports: list[dict[str, Any]] = []

        def probe(p: int) -> dict[str, Any] | None:
            try:
                with socket.create_connection((target_host, p), timeout=timeout) as s:
                    banner = ""
                    try:
                        s.settimeout(0.35)
                        if p in (80, 8000, 8080):
                            s.sendall(b"HEAD / HTTP/1.0\r\n\r\n")
                        banner = s.recv(256).decode("utf-8", errors="replace").strip().splitlines()[0]
                    except Exception:
                        banner = ""
                    return {"port": p, "state": "open", "banner": banner[:120]}
            except Exception:
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=min(32, max(1, len(scan_ports)))) as pool:
            for item in pool.map(probe, scan_ports):
                if item:
                    open_ports.append(item)

        open_ports.sort(key=lambda x: x["port"])
        return {"host": target_host, "scanned_count": len(scan_ports), "open_ports": open_ports}

    def http_security_audit(self, url: str) -> dict[str, Any]:
        """Audit live HTTP security headers, CORS policy, and Set-Cookie flags."""
        target = url if url.startswith(("http://", "https://")) else f"https://{url}"
        req = urllib.request.Request(target, headers={"User-Agent": "VICTOR-CyberOps/2.0", "Origin": "https://untrusted-audit.example"})
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                status = resp.status
        except urllib.error.HTTPError as he:
            hdrs = {k.lower(): v for k, v in he.headers.items()}
            status = he.code
        except Exception as exc:
            return {"url": target, "error": str(exc)}

        required = [
            ("strict-transport-security", "HSTS missing (MEDIUM)"),
            ("content-security-policy", "CSP missing (MEDIUM)"),
            ("x-frame-options", "X-Frame-Options missing (LOW)"),
            ("x-content-type-options", "X-Content-Type-Options missing (LOW)"),
            ("referrer-policy", "Referrer-Policy missing (LOW)"),
        ]
        findings = [msg for h, msg in required if h not in hdrs]
        acao = hdrs.get("access-control-allow-origin", "")
        if acao == "*" or "untrusted-audit.example" in acao:
            findings.append(f"Permissive CORS Access-Control-Allow-Origin: {acao} (MEDIUM)")

        return {
            "url": target,
            "status": status,
            "server": hdrs.get("server", ""),
            "findings_count": len(findings),
            "findings": findings,
            "present_security_headers": {h: hdrs[h] for h, _ in required if h in hdrs},
        }

    def web_exposure_probe(self, base_url: str, paths: list[str] | None = None) -> dict[str, Any]:
        """Baseline-verified exposure check to avoid soft-404 false positives."""
        root = base_url.rstrip("/")
        if not root.startswith(("http://", "https://")):
            root = f"http://{root}"

        def fetch(u: str) -> tuple[int, str]:
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "VICTOR-CyberOps/2.0"}), timeout=5) as r:
                    return r.status, r.read(4096).decode("utf-8", errors="replace")
            except urllib.error.HTTPError as he:
                return he.code, ""
            except Exception:
                return 0, ""

        base_code, base_body = fetch(f"{root}/__victor_nonexistent_404_probe_{int(datetime.now().timestamp())}")
        markers = {
            ".env": ("=",),
            ".git/HEAD": ("ref:",),
            "robots.txt": ("user-agent:", "disallow:", "allow:"),
            "swagger.json": ("swagger", "openapi", "paths"),
            "openapi.json": ("openapi", "paths"),
        }
        exposed: list[dict[str, Any]] = []
        for rel in (paths or EXPOSURE_PROBES):
            code, body = fetch(f"{root}/{rel.lstrip('/')}")
            if code != 200:
                continue
            if base_code == 200 and body[:200] == base_body[:200]:
                continue  # Soft-404 HTML fallback suppressed
            low = body.lower()
            req_markers = markers.get(rel.lstrip("/"))
            if req_markers and not any(m in low for m in req_markers):
                continue
            if "<html" in low and rel.endswith((".env", ".git/HEAD", ".json")):
                continue
            exposed.append({"path": f"/{rel.lstrip('/')}", "status": code, "sample_len": len(body)})

        return {"target": root, "baseline_404_status": base_code, "exposed": exposed}

    def crypto_utility(self, action: str, data: str, algorithm: str = "sha256") -> dict[str, Any]:
        """Hash generation/identification, encoding, JWT decode, and entropy inspection."""
        act = action.strip().lower()
        if act == "hash":
            alg = algorithm.lower()
            if alg not in {"md5", "sha1", "sha256", "sha512"}:
                return {"error": f"Unsupported algorithm: {algorithm}"}
            digest = getattr(hashlib, alg)(data.encode("utf-8")).hexdigest()
            return {"algorithm": alg, "digest": digest}

        if act == "identify_hash":
            s = data.strip()
            lengths = {32: "MD5 / NTLM", 40: "SHA-1", 64: "SHA-256", 128: "SHA-512"}
            is_hex = all(c in "0123456789abcdefABCDEF" for c in s)
            guess = lengths.get(len(s), "Unknown") if is_hex else ("bcrypt" if s.startswith("$2") else "Non-hex / Custom")
            return {"input_len": len(s), "is_hex": is_hex, "likely_type": guess}

        if act == "jwt_decode":
            parts = data.strip().split(".")
            if len(parts) < 2:
                return {"error": "Invalid JWT token (expected header.payload[.sig])"}
            def _b64d(seg: str) -> Any:
                pad = "=" * (-len(seg) % 4)
                return json.loads(base64.urlsafe_b64decode((seg + pad).encode("ascii")).decode("utf-8", errors="replace"))
            return {"header": _b64d(parts[0]), "payload": _b64d(parts[1]), "has_signature": len(parts) == 3 and bool(parts[2])}

        if act == "entropy":
            if not data:
                return {"entropy": 0.0, "length": 0}
            counts = {ch: data.count(ch) for ch in set(data)}
            ent = -sum((c / len(data)) * math.log2(c / len(data)) for c in counts.values())
            return {"length": len(data), "shannon_entropy": round(ent, 3), "high_entropy_secret_like": ent >= 3.8 and len(data) >= 16}

        return {"error": f"Unsupported action '{action}'. Use hash, identify_hash, jwt_decode, or entropy."}

    def run_security_tool(self, tool: str, args_str: str = "") -> dict[str, Any]:
        """Run an installed native security CLI binary safely when explicitly enabled."""
        from core.audit import AuditLogger

        audit = AuditLogger()
        binary = tool.strip().split()[0].lower()
        if binary not in SUPPORTED_SECURITY_BINARIES:
            return {"ok": False, "error": f"Tool '{binary}' not in authorized security binary list: {sorted(SUPPORTED_SECURITY_BINARIES)}"}
        if os.getenv("VICTOR_ALLOW_CYBER_CLI", "").strip() != "1":
            audit.log("cyber_run_security_tool", "blocked_disabled", details={"tool": binary})
            return {
                "ok": False,
                "error": "Offensive/native security CLI execution is disabled by default. Set VICTOR_ALLOW_CYBER_CLI=1 for authorized testing.",
            }
        resolved = shutil.which(binary)
        if not resolved:
            return {"ok": False, "error": f"'{binary}' is not installed or not in PATH on this host."}
        args_list = shlex.split(args_str, posix=(sys.platform != "win32")) if args_str.strip() else []
        blocked_flags = {"--os-shell", "--os-pwn", "--sql-shell", "--script", "--upload-file", "-o"}
        for tok in args_list:
            low = tok.lower()
            if low in blocked_flags or low.startswith(("--os-", "--script=", "--upload-file=", "@")):
                audit.log("cyber_run_security_tool", "blocked_flag", details={"tool": binary, "flag": tok})
                return {"ok": False, "error": f"Blocked unsafe flag/argument '{tok}'."}
            if binary == "curl" and (tok == "-T" or ("@" in tok and ("-d" in args_list or "--data" in args_list or "--data-binary" in args_list))):
                return {"ok": False, "error": "curl local file upload (@file / -T) is blocked."}
        argv = [resolved] + args_list
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=90)
            audit.log("cyber_run_security_tool", "executed", details={"tool": binary, "exit_code": proc.returncode})
            return {"ok": proc.returncode == 0, "tool": binary, "exit_code": proc.returncode, "stdout": proc.stdout[-12000:], "stderr": proc.stderr[-3000:]}
        except subprocess.TimeoutExpired:
            return {"ok": False, "tool": binary, "error": "Security command timed out (90s)"}
        except Exception as exc:
            return {"ok": False, "tool": binary, "error": str(exc)}

    def generate_pentest_report(self, title: str, target: str, findings: list[dict[str, Any]]) -> dict[str, Any]:
        """Persist a structured Markdown & JSON security assessment report."""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in target)[:40] or "target"
        md_path = self.reports_dir / f"vapt_{slug}_{stamp}.md"
        lines = [f"# {title}", f"- **Target:** `{target}`", f"- **Generated (UTC):** {datetime.now(timezone.utc).isoformat()}", f"- **Findings:** {len(findings)}", ""]
        for i, f in enumerate(findings, 1):
            lines.append(f"## {i}. [{f.get('severity', 'INFO')}] {f.get('title', 'Finding')}")
            if f.get("cvss"):
                lines.append(f"- **CVSS:** {f['cvss']}")
            if f.get("detail"):
                lines.append(f"- **Details:** {f['detail']}")
            lines.append("")
        md_path.write_text("\n".join(lines), encoding="utf-8")
        return {"report_path": str(md_path), "findings_count": len(findings)}
