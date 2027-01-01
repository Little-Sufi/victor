"""VICTOR Local Autonomous Workflow & Self-Correction Artifact Engine.

Runs multi-step autonomous directory inspection, batch code/document analysis,
self-correcting execution loops, and verification artifacts purely on local
open-weights endpoints (Ollama, LM Studio, LiteRT-LM / vLLM) with zero API cost.
"""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.app_config import get_project_root


class LocalAutonomousEngine:
    """Orchestrates offline multi-backend discovery, batch analysis, and verified execution artifacts."""

    DEFAULT_ENDPOINTS = (
        ("ollama", "http://127.0.0.1:11434/api/tags", "ollama"),
        ("lm_studio", "http://127.0.0.1:1234/v1/models", "openai"),
        ("vllm_or_local_api", "http://127.0.0.1:8000/v1/models", "openai"),
    )

    def __init__(self, project_root: Path | None = None) -> None:
        self.project_root = Path(project_root) if project_root else get_project_root()
        self.artifacts_dir = self.project_root / "data" / "artifacts"
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    def discover_local_endpoints(self, timeout: float = 1.5) -> dict[str, Any]:
        """Probe active local LLM runtimes (Ollama, LM Studio, OpenAI-compatible servers) dynamically."""
        found: list[dict[str, Any]] = []
        for name, url, kind in self.DEFAULT_ENDPOINTS:
            try:
                req = urllib.request.Request(url, method="GET")
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8", errors="replace"))
                        if kind == "ollama":
                            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
                        else:
                            models = [m.get("id", "") for m in data.get("data", []) if m.get("id")]
                        found.append({"backend": name, "url": url, "kind": kind, "models": models})
            except Exception:
                continue
        return {"backends_online": len(found), "endpoints": found}

    def batch_analyze_directory(
        self,
        directory: str,
        *,
        extensions: tuple[str, ...] = (".py", ".js", ".ts", ".md", ".txt", ".json", ".html"),
        max_files: int = 80,
    ) -> dict[str, Any]:
        """Inspect all matching text/code files in a local folder and report sizes, line counts, and syntax issues."""
        import ast

        root = Path(directory).expanduser().resolve()
        if not root.is_dir():
            return {"ok": False, "error": f"Directory not found: {root}"}

        items: list[dict[str, Any]] = []
        syntax_errors: list[dict[str, Any]] = []
        for path in sorted(root.rglob("*")):
            if len(items) >= max_files:
                break
            if not path.is_file() or any(part in {".git", "node_modules", "__pycache__", ".venv"} for part in path.parts):
                continue
            if path.suffix.lower() not in extensions:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                lines = text.splitlines()
                entry: dict[str, Any] = {
                    "file": str(path.relative_to(root)),
                    "lines": len(lines),
                    "bytes": path.stat().st_size,
                    "status": "ok",
                }
                if path.suffix.lower() == ".py":
                    try:
                        ast.parse(text)
                    except SyntaxError as exc:
                        entry["status"] = "syntax_error"
                        syntax_errors.append({"file": entry["file"], "line": exc.lineno, "error": exc.msg})
                items.append(entry)
            except Exception:
                continue

        return {
            "ok": True,
            "directory": str(root),
            "files_scanned": len(items),
            "syntax_errors_count": len(syntax_errors),
            "syntax_errors": syntax_errors,
            "files": items,
        }

    def verify_and_record_artifact(
        self,
        title: str,
        command: str,
        *,
        cwd: str | None = None,
        timeout: int = 45,
    ) -> dict[str, Any]:
        """Execute a validated verification command (shell=False) and save a Verification Artifact."""
        import shlex
        from core.audit import AuditLogger
        from core.safety import validate_command

        work_dir = Path(cwd).expanduser().resolve() if cwd else self.project_root
        safety = validate_command(command)
        audit = AuditLogger()
        if not safety.allowed:
            audit.log("verify_and_record_artifact", "safety_blocked", details={"title": title, "command": command, "reason": safety.message})
            return {"ok": False, "passed": False, "exit_code": -1, "stdout": "", "stderr": safety.message, "command": command, "cwd": str(work_dir)}
        try:
            argv = shlex.split(command)
            if not argv:
                return {"ok": False, "passed": False, "exit_code": -1, "stdout": "", "stderr": "Empty command.", "command": command, "cwd": str(work_dir)}
            proc = subprocess.run(
                argv,
                shell=False,
                capture_output=True,
                text=True,
                cwd=str(work_dir),
                timeout=timeout,
            )
            passed = proc.returncode == 0
            stdout = proc.stdout[-8000:] if proc.stdout else ""
            stderr = proc.stderr[-3000:] if proc.stderr else ""
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            passed, stdout, stderr, rc = False, "", f"Verification timed out ({timeout}s)", -1
        except Exception as exc:
            passed, stdout, stderr, rc = False, "", str(exc), -1
        audit.log("verify_and_record_artifact", "passed" if passed else "failed", details={"title": title, "command": command, "exit_code": rc})

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        slug = "".join(c if c.isalnum() or c in "-_" else "_" for c in title.lower())[:36] or "verify"
        art_path = self.artifacts_dir / f"artifact_{slug}_{stamp}.json"
        payload = {
            "title": title,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "command": command,
            "cwd": str(work_dir),
            "passed": passed,
            "exit_code": rc,
            "stdout": stdout,
            "stderr": stderr,
        }
        art_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return {**payload, "artifact_path": str(art_path)}
