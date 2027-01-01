"""VICTOR Security Orientation, Hardening & Defensive Posture Engineering Suite.

Provides authorized defensive host assessment:
- Loopback vs. external socket exposure auditing
- SHA-256 File Integrity Monitoring (FIM) for critical system & config files
- Workspace secret/credential hygiene scanning (masked reporting)
- Process anomaly & resource exhaustion checks
- Cross-platform host firewall inspection (Linux ufw/nft/iptables, Windows AdvFirewall)
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

from core.app_config import VictorConfigManager, get_project_root


_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI API Key", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("GitHub PAT", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("AWS Access Key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("Google API Key", re.compile(r"AIza[0-9A-Za-z\-_]{35}")),
    ("Google Auth API Key", re.compile(r"AQ\.[0-9A-Za-z\-_]{30,}")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class SecurityPostureEngine:
    """Authorized defensive security assessment & integrity monitoring controller."""

    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root = project_root or get_project_root()
        self.data_dir = self.project_root / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.baseline_file = self.data_dir / "security_baseline.json"
        self.cfg = VictorConfigManager()

    def audit_listening_ports(self) -> dict[str, Any]:
        """Inspects local listening TCP/UDP sockets to detect external surface exposure."""
        loopback_only: list[dict[str, Any]] = []
        external_exposed: list[dict[str, Any]] = []
        try:
            for conn in psutil.net_connections(kind="inet"):
                if conn.status != psutil.CONN_LISTEN:
                    continue
                ip = conn.laddr.ip if conn.laddr else ""
                port = conn.laddr.port if conn.laddr else 0
                proc_name = ""
                if conn.pid:
                    try:
                        proc_name = psutil.Process(conn.pid).name()
                    except Exception:
                        proc_name = "unknown"

                entry = {"ip": ip, "port": port, "pid": conn.pid, "process": proc_name}
                if ip in {"127.0.0.1", "::1"} or ip.startswith("127."):
                    loopback_only.append(entry)
                else:
                    external_exposed.append(entry)
        except Exception as e:
            return {"status": "limited", "error": str(e), "loopback": loopback_only, "external": external_exposed}

        return {
            "status": "secure" if not external_exposed else "review_recommended",
            "loopback_count": len(loopback_only),
            "external_count": len(external_exposed),
            "loopback": loopback_only,
            "external": external_exposed,
        }

    def create_integrity_baseline(self, paths: list[str] | None = None) -> dict[str, Any]:
        """Creates SHA-256 baseline checksums for critical configs and core guards."""
        watch_list = paths or self.cfg.get(
            "security.integrity_watch_paths",
            ["config/victor_settings.json", "config/mcp_servers.json", "core/safety.py"],
        )
        hashes: dict[str, dict[str, Any]] = {}
        for rel in watch_list:
            target = Path(rel)
            if not target.is_absolute():
                target = self.project_root / rel
            if target.is_file():
                hashes[str(rel)] = {
                    "path": str(target),
                    "sha256": _sha256_file(target),
                    "size": target.stat().st_size,
                    "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                }

        payload = {"created_at": time.strftime("%Y-%m-%d %H:%M:%S"), "files": hashes}
        self.baseline_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return {"status": "baseline_created", "monitored_files": len(hashes), "baseline_path": str(self.baseline_file)}

    def verify_file_integrity(self) -> dict[str, Any]:
        """Verifies monitored files against the stored SHA-256 integrity baseline."""
        if not self.baseline_file.is_file():
            return self.create_integrity_baseline()

        baseline = json.loads(self.baseline_file.read_text(encoding="utf-8")).get("files", {})
        verified: list[str] = []
        modified: list[dict[str, Any]] = []
        missing: list[str] = []

        for rel, meta in baseline.items():
            target = Path(meta.get("path", self.project_root / rel))
            if not target.is_file():
                missing.append(rel)
                continue
            current_hash = _sha256_file(target)
            if current_hash == meta.get("sha256"):
                verified.append(rel)
            else:
                modified.append({"file": rel, "expected": meta.get("sha256"), "actual": current_hash})

        return {
            "status": "intact" if not modified and not missing else "drift_detected",
            "verified_count": len(verified),
            "modified": modified,
            "missing": missing,
        }

    def scan_workspace_secrets(self, root_path: str | None = None, limit: int = 50) -> dict[str, Any]:
        """Scans non-.env project files for exposed credentials, masking findings safely."""
        scan_root = Path(root_path).resolve() if root_path else self.project_root
        findings: list[dict[str, Any]] = []
        skip_dirs = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
        skip_names = {".env", "victor_error.log"}
        scanned_files = 0

        for current_root, dirs, files in os.walk(scan_root):
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            for fname in files:
                if fname in skip_names or not fname.endswith((".py", ".json", ".yaml", ".yml", ".md", ".sh", ".ps1")):
                    continue
                fpath = Path(current_root) / fname
                scanned_files += 1
                try:
                    content = fpath.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for label, pattern in _SECRET_PATTERNS:
                    for m in pattern.finditer(content):
                        raw = m.group(0)
                        masked = raw[:4] + "****" + raw[-4:] if len(raw) > 10 else "****"
                        findings.append({
                            "file": str(fpath),
                            "type": label,
                            "preview": masked,
                        })
                        if len(findings) >= limit:
                            return {
                                "status": "findings_detected",
                                "scanned_files": scanned_files,
                                "findings": findings,
                            }

        return {
            "status": "clean" if not findings else "findings_detected",
            "scanned_files": scanned_files,
            "findings_count": len(findings),
            "findings": findings,
        }

    def audit_processes(self) -> dict[str, Any]:
        """Checks host processes for zombies or high-CPU anomalies."""
        zombies: list[dict[str, Any]] = []
        high_cpu: list[dict[str, Any]] = []
        try:
            for proc in psutil.process_iter(["pid", "name", "status", "cpu_percent", "exe"]):
                info = proc.info
                if info.get("status") == psutil.STATUS_ZOMBIE:
                    zombies.append({"pid": info["pid"], "name": info.get("name")})
                if (info.get("cpu_percent") or 0.0) > 85.0:
                    high_cpu.append({"pid": info["pid"], "name": info.get("name"), "cpu": info.get("cpu_percent")})
        except Exception as e:
            return {"status": "error", "message": str(e)}

        return {
            "status": "healthy" if not zombies else "attention_needed",
            "zombie_count": len(zombies),
            "zombies": zombies,
            "high_cpu": high_cpu,
        }

    def check_firewall(self) -> dict[str, Any]:
        """Checks host firewall activation status cleanly without elevated credentials."""
        if os.name == "nt":
            try:
                res = subprocess.run(
                    ["netsh", "advfirewall", "show", "allprofiles", "state"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                return {"platform": "windows", "output": res.stdout.strip()[:600]}
            except Exception as e:
                return {"platform": "windows", "status": "unknown", "error": str(e)}

        for tool, args in [("ufw", ["ufw", "status"]), ("firewall-cmd", ["firewall-cmd", "--state"])]:
            if shutil.which(tool):
                try:
                    res = subprocess.run(args, capture_output=True, text=True, timeout=4)
                    return {"platform": "linux", "tool": tool, "output": (res.stdout or res.stderr).strip()[:400]}
                except Exception:
                    pass
        return {"platform": "linux", "status": "no_unprivileged_firewall_cli", "note": "Socket loopback audit active."}

    def generate_posture_report(self) -> dict[str, Any]:
        """Executes a complete defensive posture assessment and computes health score."""
        ports = self.audit_listening_ports()
        fim = self.verify_file_integrity()
        procs = self.audit_processes()
        fw = self.check_firewall()

        score = 100
        if ports.get("external_count", 0) > 0:
            score -= 15
        if fim.get("status") == "drift_detected":
            score -= 20
        if procs.get("zombie_count", 0) > 0:
            score -= 5

        return {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "posture_score": max(0, score),
            "socket_audit": ports,
            "file_integrity": fim,
            "process_audit": procs,
            "firewall": fw,
        }
