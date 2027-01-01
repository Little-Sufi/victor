"""Self-Evolving Cognitive Code Modification Engine for VICTOR."""

from __future__ import annotations

import ast
import logging
import os
import pathlib

from core.app_config import get_project_root
from core.audit import AuditLogger

logger = logging.getLogger("victor.self_mod")

_PROTECTED_FILES = {
    "core/safety.py",
    "core/permissions.py",
    "core/audit.py",
    "core/self_modification.py",
    "core/adaptive_engine.py",
    "core/skill_forge.py",
    "config/permissions.json",
    ".env",
}


class SelfModificationEngine:
    """Guarded source inspection and patch engine (opt-in via VICTOR_ALLOW_SELF_MOD=1)."""

    def __init__(self, project_root: str | pathlib.Path | None = None, audit: AuditLogger | None = None) -> None:
        self.project_root = (pathlib.Path(project_root) if project_root else get_project_root()).resolve()
        self.audit = audit or AuditLogger()

    def _resolve_safe_path(self, relative_path: str) -> pathlib.Path | None:
        raw = (relative_path or "").strip()
        if not raw or os.path.isabs(raw):
            return None
        candidate = (self.project_root / raw).resolve()
        try:
            candidate.relative_to(self.project_root)
        except ValueError:
            return None
        return candidate

    def inspect_module(self, module_name: str) -> str:
        """Read source code of a core module inside ``core/``."""
        name = (module_name or "").strip().removesuffix(".py")
        if not name or "/" in name or "\\" in name or ".." in name or not name.replace("_", "").isalnum():
            return f"Invalid module name: {module_name}"
        target = self._resolve_safe_path(f"core/{name}.py")
        if target is None or not target.is_file():
            return f"Module {name} not found."
        return target.read_text(encoding="utf-8")[:4000]

    def apply_code_patch(self, relative_path: str, search_text: str, replace_text: str) -> str:
        """Apply a targeted patch within the repository when explicitly enabled."""
        if os.getenv("VICTOR_ALLOW_SELF_MOD", "").strip() != "1":
            self.audit.log("self_modification", "blocked_disabled", details={"relative_path": relative_path})
            return "Self-modification is disabled by default. Set VICTOR_ALLOW_SELF_MOD=1 to enable."
        target = self._resolve_safe_path(relative_path)
        if target is None:
            self.audit.log("self_modification", "blocked_traversal", details={"relative_path": relative_path})
            return f"Blocked invalid or out-of-root path: {relative_path}"
        rel_posix = target.relative_to(self.project_root).as_posix()
        if rel_posix in _PROTECTED_FILES or rel_posix.startswith(".git/"):
            self.audit.log("self_modification", "blocked_protected", details={"relative_path": rel_posix})
            return f"Refusing to modify protected file: {rel_posix}"
        if not target.is_file():
            return f"Path {rel_posix} does not exist."
        content = target.read_text(encoding="utf-8")
        if search_text not in content:
            return "Search text not found in target file."
        new_content = content.replace(search_text, replace_text, 1)
        if target.suffix == ".py":
            try:
                ast.parse(new_content)
            except SyntaxError as exc:
                return f"Patch rejected due to Python SyntaxError at line {exc.lineno}: {exc.msg}"
        backup_path = target.with_suffix(target.suffix + ".bak")
        backup_path.write_text(content, encoding="utf-8")
        target.write_text(new_content, encoding="utf-8")
        self.audit.log("self_modification", "patched", details={"relative_path": rel_posix, "backup": str(backup_path)})
        return f"Patched {rel_posix} (backup saved to {backup_path.name})."
