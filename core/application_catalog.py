"""Safe, lazy discovery and dispatch of locally installed applications.

The catalog deliberately stores launchable argv values instead of a shell
command.  User text is used only to select an already-discovered entry; it is
never interpolated into a command line.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable


_STOP_WORDS = {
    "a", "an", "app", "application", "launch", "me", "my", "open", "please",
    "run", "start", "the", "up",
}


def _terms(value: str) -> list[str]:
    return [
        word
        for word in re.findall(r"[\w]+", value.casefold(), flags=re.UNICODE)
        if len(word) > 1 and word not in _STOP_WORDS
    ]


class ApplicationCatalog:
    """Discover applications and launch only catalog-owned targets.

    ``platform`` is injectable for deterministic tests (``"windows"`` or
    ``"linux"``); by default it follows the current host.  Discovery is lazy
    and cached for ``cache_ttl`` seconds.  Discovery failures are retained in
    :meth:`status` so callers can distinguish an empty catalog from an
    unavailable source.
    """

    def __init__(
        self,
        *,
        cache_ttl: float = 300.0,
        platform: str | None = None,
        startapps_timeout: float = 1.5,
    ) -> None:
        self.cache_ttl = max(0.0, float(cache_ttl))
        self.platform = (platform or ("windows" if os.name == "nt" else sys.platform)).casefold()
        self.startapps_timeout = max(0.1, float(startapps_timeout))
        self._entries: list[dict[str, Any]] = []
        self._loaded_at = 0.0
        self._refreshing = False
        self._sources: dict[str, str] = {}
        self._errors: list[str] = []

    def list(self, limit: int = 100, *, refresh: bool = False) -> list[dict[str, Any]]:
        """Return stable, bounded application records."""
        self._ensure_loaded(refresh=refresh)
        count = max(1, min(int(limit), 500))
        return [dict(entry) for entry in self._entries[:count]]

    def search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search names, aliases and target basenames by relevance."""
        self._ensure_loaded()
        count = max(1, min(int(limit), 100))
        query = str(query or "").strip()
        if not query:
            return self.list(count)
        ranked = self._rank(query)
        return [dict(entry) for _, entry in ranked[:count]]

    def launch(self, query: str) -> dict[str, Any]:
        """Dispatch a selected catalog entry without invoking a shell.

        A successful dispatch means the OS accepted the process/start-file
        request.  It does not claim that a window focused or that the app
        finished starting.
        """
        self._ensure_loaded()
        requested = str(query or "").strip()
        if not requested:
            return self._result("not_found", requested, message="Application name or path is required.")

        # Check learned adaptive associations first
        try:
            from core.adaptive_engine import AdaptiveEngine
            adapted = AdaptiveEngine.get_association("applications", requested)
            if adapted:
                adapted_matches = self._rank(str(adapted))
                if adapted_matches:
                    matches = adapted_matches
                else:
                    direct_adapted = self._direct_path_entry(str(adapted))
                    if direct_adapted:
                        matches = [(1000.0, direct_adapted)]
                    else:
                        matches = self._rank(requested)
            else:
                matches = self._rank(requested)
        except Exception:
            matches = self._rank(requested)
        # An explicit existing executable path is safe to dispatch as one argv
        # element, including paths containing spaces.  It still cannot inject
        # shell operators because shell=False is always used below.
        direct = self._direct_path_entry(requested)
        if direct is not None:
            matches = [(1000.0, direct)]

        if not matches:
            return self._result("not_found", requested, message="No discovered application matched the request.")

        best_score = matches[0][0]
        best = [entry for score, entry in matches if score == best_score]
        if len(best) > 1:
            return self._result(
                "ambiguous",
                requested,
                alternatives=[self._public_entry(item) for item in best[:5]],
                message="More than one application matches the request.",
            )

        entry = best[0]
        try:
            receipt = self._dispatch(entry)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            return self._result(
                "not_found",
                requested,
                application=self._public_entry(entry),
                message=f"The application could not be dispatched: {exc}",
            )
        result = self._result(
            "dispatched",
            requested,
            application=self._public_entry(entry),
            message="Launch request dispatched; focus and startup were not verified.",
        )
        result.update(receipt)
        return result

    def status(self) -> dict[str, Any]:
        """Return inspectable cache/source availability without forcing a scan."""
        unsupported = self.platform not in {"windows", "win32", "linux", "linux2"}
        return {
            "available": not unsupported and not (self._loaded_at and not self._entries and self._errors),
            "platform": self.platform,
            "cached": bool(self._loaded_at),
            "entry_count": len(self._entries),
            "last_refresh": self._loaded_at or None,
            "sources": dict(self._sources),
            "errors": list(self._errors),
            "unavailable": [name for name, state in self._sources.items() if state == "unavailable"],
        }

    get_status = status

    @property
    def availability(self) -> dict[str, Any]:
        """Property form for callers that expose health alongside results."""
        return self.status()

    def refresh(self) -> list[dict[str, Any]]:
        return self.list(refresh=True)

    def _ensure_loaded(self, *, refresh: bool = False) -> None:
        if self._refreshing:
            return
        if not refresh and self._loaded_at and (time.monotonic() - self._loaded_at) < self.cache_ttl:
            return
        self._refreshing = True
        try:
            self._entries = self._discover()
            self._loaded_at = time.monotonic()
        finally:
            self._refreshing = False

    def _discover(self) -> list[dict[str, Any]]:
        self._sources = {}
        self._errors = []
        candidates: list[dict[str, Any]] = []
        if self.platform in {"windows", "win32"}:
            candidates.extend(self._windows_path())
            candidates.extend(self._windows_start_menu())
            candidates.extend(self._windows_app_paths())
            candidates.extend(self._windows_start_apps())
        elif self.platform in {"linux", "linux2"}:
            candidates.extend(self._path_entries())
            candidates.extend(self._linux_desktop_entries())
        else:
            self._errors.append(f"Unsupported platform: {self.platform}")
        return self._dedupe(candidates)

    def _path_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        path_value = os.environ.get("PATH", "")
        if not path_value:
            self._sources["path"] = "unavailable"
            return entries
        seen: set[str] = set()
        for directory in path_value.split(os.pathsep):
            if not directory:
                continue
            try:
                with os.scandir(directory) as scan:
                    for item in scan:
                        if not item.is_file() or item.name.startswith("."):
                            continue
                        if os.name != "nt" and not os.access(item.path, os.X_OK):
                            continue
                        key = os.path.normcase(os.path.abspath(item.path))
                        if key in seen:
                            continue
                        seen.add(key)
                        entries.append(self._entry(Path(item.name).stem, item.path, [item.path], "path", aliases=[item.name]))
            except (OSError, PermissionError):
                continue
        self._sources["path"] = "available" if entries else "empty"
        return entries

    def _windows_path(self) -> list[dict[str, Any]]:
        entries = self._path_entries()
        suffixes = {".exe", ".com", ".bat", ".cmd", ".msi"}
        filtered = [entry for entry in entries if Path(str(entry["target"])).suffix.casefold() in suffixes]
        self._sources["path"] = "available" if filtered else self._sources.get("path", "empty")
        return filtered

    def _windows_start_menu(self) -> list[dict[str, Any]]:
        roots = [
            os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
            os.path.join(os.environ.get("PROGRAMDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        ]
        entries: list[dict[str, Any]] = []
        found_root = False
        for root in roots:
            if not root or not os.path.isdir(root):
                continue
            found_root = True
            try:
                for directory, _, files in os.walk(root):
                    for filename in files:
                        if not filename.casefold().endswith(".lnk"):
                            continue
                        shortcut = os.path.join(directory, filename)
                        name = os.path.splitext(filename)[0]
                        entries.append(self._entry(name, shortcut, [shortcut], "start_menu"))
            except OSError as exc:
                self._errors.append(f"Start Menu: {exc}")
        self._sources["start_menu"] = "available" if found_root else "unavailable"
        return entries

    def _windows_app_paths(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        try:
            import winreg  # type: ignore
        except ImportError:
            self._sources["app_paths"] = "unavailable"
            return entries
        roots = [winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE]
        for hive in roots:
            key_path = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
            try:
                with winreg.OpenKey(hive, key_path) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        try:
                            subname = winreg.EnumKey(root, index)
                            with winreg.OpenKey(root, subname) as app_key:
                                target, _ = winreg.QueryValueEx(app_key, None)
                            if target:
                                argv = self._safe_command_argv(str(target))
                                if argv:
                                    entries.append(self._entry(Path(subname).stem, argv[0], argv, "app_paths", aliases=[subname]))
                        except (OSError, ValueError):
                            continue
            except OSError:
                continue
        self._sources["app_paths"] = "available" if entries else "empty"
        return entries

    def _windows_start_apps(self) -> list[dict[str, Any]]:
        command = [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
        ]
        try:
            completed = subprocess.run(
                command, shell=False, capture_output=True, text=True,
                timeout=self.startapps_timeout, check=False,
            )
            if completed.returncode != 0:
                self._sources["start_apps"] = "unavailable"
                return []
            raw = json.loads(completed.stdout or "[]")
            records = raw if isinstance(raw, list) else [raw]
            entries = []
            for item in records:
                if not isinstance(item, dict) or not item.get("Name") or not item.get("AppID"):
                    continue
                app_id = str(item["AppID"])
                target = rf"shell:AppsFolder\{app_id}"
                entries.append(self._entry(str(item["Name"]), target, ["explorer.exe", target], "start_apps", aliases=[app_id]))
            self._sources["start_apps"] = "available" if entries else "empty"
            return entries
        except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
            self._sources["start_apps"] = "unavailable"
            self._errors.append(f"StartApps: {exc}")
            return []

    def _linux_desktop_entries(self) -> list[dict[str, Any]]:
        roots: list[str] = []
        for base in [os.environ.get("XDG_DATA_HOME", "")]:
            if base:
                roots.append(os.path.join(base, "applications"))
        roots.extend(os.path.join(base, "applications") for base in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(os.pathsep) if base)
        roots.append(os.path.expanduser("~/.local/share/applications"))
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for root in roots:
            if not os.path.isdir(root):
                continue
            try:
                for filename in os.listdir(root):
                    if not filename.endswith(".desktop"):
                        continue
                    path = os.path.join(root, filename)
                    if path in seen:
                        continue
                    seen.add(path)
                    values: dict[str, str] = {}
                    in_entry = False
                    with open(path, "r", encoding="utf-8", errors="replace") as handle:
                        for line in handle:
                            line = line.strip()
                            if line == "[Desktop Entry]":
                                in_entry = True
                            elif line.startswith("["):
                                in_entry = False
                            elif in_entry and "=" in line:
                                key, value = line.split("=", 1)
                                values[key] = value
                    if values.get("Type", "Application") != "Application" or values.get("NoDisplay", "false").casefold() == "true":
                        continue
                    argv = self._desktop_exec_argv(values.get("Exec", ""))
                    if argv:
                        entries.append(self._entry(values.get("Name", Path(filename).stem), path, argv, "desktop"))
            except (OSError, ValueError) as exc:
                self._errors.append(f"Desktop entries: {exc}")
        self._sources["desktop"] = "available" if entries else "empty"
        return entries

    @staticmethod
    def _desktop_exec_argv(command: str) -> list[str]:
        if not command:
            return []
        try:
            return [token for token in shlex.split(command) if token not in {"%f", "%F", "%u", "%U", "%i", "%c", "%k"} and not token.startswith("%")]
        except ValueError:
            return []

    @staticmethod
    def _safe_command_argv(command: str) -> list[str]:
        command = command.strip()
        # App Paths values are occasionally unquoted even when the executable
        # lives below ``Program Files``.  Recover that executable as one argv
        # item before applying the regular Windows-ish tokenizer.
        executable = re.match(r"^(.+?\.(?:exe|com|bat|cmd|msi))(?:\s+(.+))?$", command, flags=re.IGNORECASE)
        if executable and not command.startswith('"'):
            first = executable.group(1)
            remainder = executable.group(2)
            try:
                tail = shlex.split(remainder, posix=False) if remainder else []
                return [first, *[part.strip('"') for part in tail]]
            except ValueError:
                return []
        try:
            return [part.strip('"') if len(part) >= 2 and part[0] == part[-1] == '"' else part for part in shlex.split(command, posix=False)]
        except ValueError:
            return []

    @staticmethod
    def _entry(name: str, target: str, argv: list[str], kind: str, aliases: Iterable[str] | None = None) -> dict[str, Any]:
        name = str(name).strip() or Path(str(target)).stem
        target = str(target)
        stable_key = f"{kind}\0{os.path.normcase(os.path.abspath(target))}\0{name.casefold()}"
        app_id = "app_" + hashlib.sha1(stable_key.encode("utf-8", "replace")).hexdigest()[:16]
        all_aliases = list(dict.fromkeys([*(aliases or []), Path(name).stem, Path(target).stem]))
        return {"id": app_id, "name": name, "target": target, "argv": list(argv), "kind": kind, "aliases": all_aliases}

    @staticmethod
    def _public_entry(entry: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in entry.items() if key != "argv"}

    def _dedupe(self, entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        by_target: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
        for entry in entries:
            key = (os.path.normcase(str(entry["target"])), tuple(str(part).casefold() for part in entry["argv"]))
            if key not in by_target:
                by_target[key] = entry
        return sorted(by_target.values(), key=lambda item: (str(item["name"]).casefold(), str(item["id"])))

    def _rank(self, query: str) -> list[tuple[float, dict[str, Any]]]:
        query_folded = query.casefold()
        query_terms = _terms(query)
        ranked: list[tuple[float, dict[str, Any]]] = []
        for entry in self._entries:
            name = str(entry["name"])
            aliases = [str(alias) for alias in entry.get("aliases", [])]
            target_name = Path(str(entry["target"])).stem
            values = [name, target_name, *aliases]
            folded_values = [value.casefold() for value in values]
            score = 0.0
            if query_folded == name.casefold():
                score += 100.0
            elif query_folded in folded_values:
                score += 80.0
            if query_folded and any(query_folded in value for value in folded_values):
                score += 20.0
            entry_terms = set(_terms(" ".join(values)))
            if query_terms:
                overlap = set(query_terms) & entry_terms
                score += len(overlap) * 15.0
                score += (len(overlap) / len(set(query_terms))) * 10.0
            if score:
                ranked.append((score, entry))
        ranked.sort(key=lambda item: (-item[0], str(item[1]["name"]).casefold(), str(item[1]["id"])))
        return ranked

    @staticmethod
    def _direct_path_entry(query: str) -> dict[str, Any] | None:
        expanded = os.path.expandvars(os.path.expanduser(query.strip().strip('"')))
        if not os.path.isfile(expanded):
            return None
        if os.name != "nt" and not os.access(expanded, os.X_OK) and not expanded.casefold().endswith((".exe", ".bat", ".cmd", ".lnk", ".ps1")):
            return None
        return ApplicationCatalog._entry(Path(expanded).stem, expanded, [expanded], "explicit_path")

    @staticmethod
    def _result(status: str, requested: str, **details: Any) -> dict[str, Any]:
        result: dict[str, Any] = {
            "status": status,
            "requested": requested,
            "success": status == "dispatched",
            "dispatched": status == "dispatched",
            "focus_verified": False,
        }
        result.update(details)
        return result

    @staticmethod
    def _dispatch(entry: dict[str, Any]) -> dict[str, Any]:
        argv = [str(part) for part in entry.get("argv", [])]
        if not argv:
            raise ValueError("catalog entry has no launch arguments")
        # Shell execution is intentionally never used.  Start Menu shortcuts
        # are opened by the OS association API; everything else uses argv.
        if entry.get("kind") == "start_menu" and hasattr(os, "startfile"):
            os.startfile(str(entry["target"]))  # type: ignore[attr-defined]
        else:
            env = None
            if sys.platform.startswith("linux"):
                env = dict(os.environ)
                if "DISPLAY" not in env:
                    env["DISPLAY"] = ":0"
                if "GDK_BACKEND" not in env:
                    env["GDK_BACKEND"] = "x11,wayland"
            subprocess.Popen(argv, shell=False, close_fds=(os.name != "nt"), env=env)
        return {"argv": argv}
