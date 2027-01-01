"""VICTOR Self-Writing Dynamic Skill Forge.

Allows VICTOR to author, AST-validate, save, hot-load, and execute reusable
Python skill modules inside ``skills/`` without restarting.
"""

from __future__ import annotations

import ast
import importlib.util
import inspect
import re
from pathlib import Path
from typing import Any, Callable

from core.app_config import get_project_root

_FORBIDDEN_IMPORTS = {
    "ctypes", "os", "sys", "subprocess", "shutil", "socket", "importlib",
    "pathlib", "pickle", "marshal", "builtins", "urllib", "http", "requests", "httpx",
}
_FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__", "open", "input", "breakpoint"}
_FORBIDDEN_ATTRS = {"system", "popen", "rmtree", "remove", "unlink", "chmod", "chown"}


class SkillForge:
    """Validates, stores, and hot-loads self-written VICTOR skill plugins."""

    def __init__(self, skills_dir: Path | None = None) -> None:
        self.skills_dir = Path(skills_dir) if skills_dir else (get_project_root() / "skills")
        self.skills_dir.mkdir(parents=True, exist_ok=True)
        self._loaded: dict[str, Callable[..., Any]] = {}

    def validate_skill_code(self, code: str) -> tuple[bool, str]:
        """Parse AST and reject syntax errors, unsafe imports, and dangerous calls."""
        try:
            tree = ast.parse(code)
        except SyntaxError as exc:
            return False, f"SyntaxError at line {exc.lineno}: {exc.msg}"

        has_run = False
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "run":
                has_run = True
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in _FORBIDDEN_IMPORTS:
                        return False, f"Forbidden module import: {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root in _FORBIDDEN_IMPORTS:
                    return False, f"Forbidden module import: {node.module}"
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
                    return False, f"Forbidden call: {node.func.id}()"
                if isinstance(node.func, ast.Attribute) and node.func.attr in _FORBIDDEN_ATTRS:
                    return False, f"Forbidden attribute call: {node.func.attr}()"
        if not has_run:
            return False, "Skill must define a top-level `def run(...)` function."
        return True, "valid"

    def create_skill(self, name: str, description: str, code: str, *, runtime: Any = None) -> dict[str, Any]:
        """Save a validated skill to ``skills/<name>.py`` and optionally hot-register into ToolRuntime."""
        slug = re.sub(r"[^a-zA-Z0-9_]", "_", name.strip().lower()).strip("_")
        if not slug:
            return {"ok": False, "error": "Invalid skill name."}

        ok, msg = self.validate_skill_code(code)
        if not ok:
            return {"ok": False, "error": msg}

        target = self.skills_dir / f"{slug}.py"
        header = f'"""VICTOR Skill: {slug}\n\n{description.strip()}\n"""\n\n'
        target.write_text(header + code.lstrip(), encoding="utf-8")

        fn = self._load_module_run(slug, target)
        if runtime is not None and fn is not None:
            self._register_into_runtime(runtime, f"skill_{slug}", description, fn)
        return {"ok": True, "skill": f"skill_{slug}", "path": str(target)}

    def _load_module_run(self, slug: str, path: Path) -> Callable[..., Any] | None:
        source = path.read_text(encoding="utf-8")
        ok, msg = self.validate_skill_code(source)
        if not ok:
            raise ValueError(f"Skill '{slug}' failed AST validation: {msg}")
        spec = importlib.util.spec_from_file_location(f"victor_skill_{slug}", str(path))
        if not spec or not spec.loader:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        fn = getattr(mod, "run", None)
        if callable(fn):
            self._loaded[slug] = fn
            return fn
        return None

    def _register_into_runtime(self, runtime: Any, tool_name: str, description: str, fn: Callable[..., Any]) -> None:
        from core.tool_registry import RegisteredTool, schema_for
        runtime.tools[tool_name] = RegisteredTool(
            name=tool_name,
            description=description.splitlines()[0] if description else f"Dynamic VICTOR skill {tool_name}",
            parameters=schema_for(fn),
            handler=fn,
        )

    def load_all_skills(self, runtime: Any = None) -> list[str]:
        """Load every valid skill file from ``skills/`` and register into ToolRuntime if supplied."""
        loaded_names: list[str] = []
        for path in sorted(self.skills_dir.glob("*.py")):
            slug = path.stem
            try:
                fn = self._load_module_run(slug, path)
                if fn:
                    desc = inspect.getdoc(fn) or inspect.getdoc(inspect.getmodule(fn)) or f"Dynamic skill {slug}"
                    if runtime is not None:
                        self._register_into_runtime(runtime, f"skill_{slug}", desc, fn)
                    loaded_names.append(f"skill_{slug}")
            except Exception:
                continue
        return loaded_names

    def list_skills(self) -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        for path in sorted(self.skills_dir.glob("*.py")):
            out.append({"name": f"skill_{path.stem}", "file": path.name})
        return out

    def run_skill(self, name: str, kwargs: dict[str, Any] | None = None) -> Any:
        slug = re.sub(r"[^a-zA-Z0-9_]", "_", name.removeprefix("skill_")).strip("_")
        fn = self._loaded.get(slug)
        if not fn:
            path = self.skills_dir / f"{slug}.py"
            if path.is_file():
                try:
                    fn = self._load_module_run(slug, path)
                except ValueError as exc:
                    return {"ok": False, "error": str(exc)}
        if not fn:
            return {"ok": False, "error": f"Skill '{name}' not found."}
        return fn(**(kwargs or {}))
