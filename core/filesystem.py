"""Comprehensive file system control for VICTOR.

Provides read, write, list, create, delete, copy, move, search, and watch
operations over the local file system.  All paths are resolved against the
user's home directory by default; protected operating-system locations are
guarded by :mod:`core.safety`.
"""

from __future__ import annotations

import os
import shutil
import glob
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .safety import is_critical_path


class FileSystemError(RuntimeError):
    """Raised when a file system operation cannot be completed."""


class FileSystemController:
    """Host file system controller for VICTOR.

    Every method returns a plain string result that the AI can speak or
    display.  Paths are expanded (``~``, environment variables) and
    normalised before use.  Protected OS roots are blocked outright.
    """

    def __init__(self, base_dir: str | None = None) -> None:
        self.base_dir = os.path.abspath(base_dir or os.path.expanduser("~"))
        self._watchers: dict[str, dict[str, Any]] = {}
        self._watcher_lock = threading.RLock()
        self._watcher_counter = 0

    # ------------------------------------------------------------------ #
    # Path helpers
    # ------------------------------------------------------------------ #
    def _resolve(self, path: str) -> str:
        expanded = os.path.expandvars(os.path.expanduser(path.strip()))
        if not os.path.isabs(expanded):
            default_target = os.path.join(self.base_dir, expanded)
            if os.path.exists(default_target):
                return os.path.normpath(default_target)

            # Check if file exists relative to the Victor project root or config directory
            project_root = Path(__file__).resolve().parent.parent
            project_target = project_root / expanded
            if project_target.exists():
                return os.path.normpath(str(project_target))

            config_target = project_root / "config" / expanded
            if config_target.exists():
                return os.path.normpath(str(config_target))

            downloads_target = Path.home() / "Downloads" / expanded
            if downloads_target.exists():
                return os.path.normpath(str(downloads_target))

            expanded = default_target
        return os.path.normpath(expanded)

    def _guard(self, path: str) -> str:
        resolved = self._resolve(path)
        if is_critical_path(resolved):
            raise FileSystemError(
                f"Protected operating-system path blocked: {resolved}"
            )
        return resolved

    # ------------------------------------------------------------------ #
    # Read / write
    # ------------------------------------------------------------------ #
    def read_file(self, path: str, max_chars: int = 50000) -> str:
        """Read the full text contents of a file.

        Args:
            path: File path (relative to base dir or absolute).
            max_chars: Maximum characters to return (default 50000).
        """
        target = self._guard(path)
        if not os.path.isfile(target):
            raise FileSystemError(f"File not found: {target}")
        try:
            bounded = max(100, min(int(max_chars), 1000000))
        except (TypeError, ValueError):
            bounded = 50000
        with open(target, "r", encoding="utf-8", errors="replace") as handle:
            content = handle.read(bounded)
        truncated = len(content) >= bounded and os.path.getsize(target) > bounded
        result = content
        if truncated:
            result += f"\n\n[... truncated at {bounded} chars; file is larger ...]"
        return result

    def write_file(self, path: str, content: str, overwrite: bool = True) -> str:
        """Write text content to a file, creating parent directories as needed.

        Args:
            path: Destination file path.
            content: Text content to write.
            overwrite: If False and the file exists, refuse to overwrite.
        """
        target = self._guard(path)
        if os.path.exists(target) and not overwrite:
            raise FileSystemError(f"File already exists and overwrite=False: {target}")
        parent = os.path.dirname(target)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(content)
        return f"Wrote {len(content)} characters to {target}."

    def append_file(self, path: str, content: str) -> str:
        """Append text content to the end of a file (creates it if missing)."""
        target = self._guard(path)
        parent = os.path.dirname(target)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(content)
        return f"Appended {len(content)} characters to {target}."

    # ------------------------------------------------------------------ #
    # Directory operations
    # ------------------------------------------------------------------ #
    def list_directory(self, path: str = ".", show_hidden: bool = False) -> str:
        """List the contents of a directory with sizes and types.

        Args:
            path: Directory path (defaults to current/base directory).
            show_hidden: Include hidden files/directories.
        """
        target = self._guard(path)
        if not os.path.isdir(target):
            raise FileSystemError(f"Not a directory: {target}")
        entries: list[tuple[str, str, str, str]] = []
        for name in os.listdir(target):
            if not show_hidden and name.startswith("."):
                continue
            full = os.path.join(target, name)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            entry_type = "dir" if os.path.isdir(full) else "file"
            size_str = (
                "<DIR>" if entry_type == "dir" else f"{round(stat.st_size / 1024, 1)} KB"
            )
            mtime = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).strftime(
                "%Y-%m-%d %H:%M"
            )
            entries.append((name, entry_type, size_str, mtime))
        entries.sort(key=lambda e: (e[1] != "dir", e[0].casefold()))
        lines = [f"Contents of {target} ({len(entries)} entries):"]
        for name, etype, size, mtime in entries:
            lines.append(
                f"  [{etype:4}] {mtime}  {size:>10}  {name}"
            )
        return "\n".join(lines)

    def create_directory(self, path: str, parents: bool = True) -> str:
        """Create a new directory."""
        target = self._guard(path)
        if os.path.exists(target):
            if os.path.isdir(target):
                return f"Directory already exists: {target}"
            raise FileSystemError(f"Path exists but is not a directory: {target}")
        os.makedirs(target, exist_ok=parents)
        return f"Created directory: {target}"

    def delete_path(self, path: str, recursive: bool = False) -> str:
        """Delete a file or empty directory."""
        target = self._guard(path)
        if not os.path.exists(target):
            raise FileSystemError(f"Path not found: {target}")
        if os.path.isdir(target) and not recursive:
            if os.listdir(target):
                raise FileSystemError(
                    f"Directory is not empty. Use recursive=True to remove: {target}"
                )
            os.rmdir(target)
            return f"Removed empty directory: {target}"
        if os.path.isdir(target) and recursive:
            shutil.rmtree(target)
            return f"Recursively removed directory tree: {target}"
        os.remove(target)
        return f"Deleted file: {target}"

    def copy_path(self, source: str, destination: str) -> str:
        """Copy a file or directory tree to a new location."""
        src = self._guard(source)
        dst = self._guard(destination)
        if not os.path.exists(src):
            raise FileSystemError(f"Source not found: {src}")
        if os.path.isdir(src):
            shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            parent = os.path.dirname(dst)
            if parent and not os.path.isdir(parent):
                os.makedirs(parent, exist_ok=True)
            shutil.copy2(src, dst)
        return f"Copied {source} -> {destination}"

    def move_path(self, source: str, destination: str) -> str:
        """Move (rename) a file or directory to a new location."""
        src = self._guard(source)
        dst = self._guard(destination)
        if not os.path.exists(src):
            raise FileSystemError(f"Source not found: {src}")
        parent = os.path.dirname(dst)
        if parent and not os.path.isdir(parent):
            os.makedirs(parent, exist_ok=True)
        shutil.move(src, dst)
        return f"Moved {source} -> {destination}"

    # ------------------------------------------------------------------ #
    # Search
    # ------------------------------------------------------------------ #
    def search_files(
        self,
        pattern: str,
        path: str = ".",
        recursive: bool = True,
        limit: int = 50,
    ) -> str:
        """Search for files matching a glob pattern."""
        target = self._guard(path)
        if not os.path.isdir(target):
            raise FileSystemError(f"Not a directory: {target}")
        search_pattern = os.path.join(target, "**", pattern) if recursive else os.path.join(target, pattern)
        matches = glob.glob(search_pattern, recursive=recursive)
        files_only = [m for m in matches if os.path.isfile(m)]
        files_only.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        bounded = max(1, min(int(limit), 200))
        results = files_only[:bounded]
        lines = [f"Found {len(results)} file(s) matching '{pattern}' in {target}:"]
        for match in results:
            rel = os.path.relpath(match, target)
            size_kb = round(os.path.getsize(match) / 1024, 1)
            lines.append(f"  {size_kb:>8} KB  {rel}")
        if len(files_only) > bounded:
            lines.append(f"\n[... {len(files_only) - bounded} more results truncated ...]")
        return "\n".join(lines)

    def search_content(self, query: str, path: str = ".", file_pattern: str = "*", limit: int = 20) -> str:
        """Search for text content inside files under a directory."""
        target = self._guard(path)
        if not os.path.isdir(target):
            raise FileSystemError(f"Not a directory: {target}")
        query_lower = query.lower()
        search_glob = os.path.join(target, "**", file_pattern)
        matches: list[tuple[str, list[tuple[int, str]]]] = []
        count = 0
        for file_path in glob.glob(search_glob, recursive=True):
            if not os.path.isfile(file_path):
                continue
            count += 1
            if count > 2000:
                break
            try:
                with open(file_path, "r", encoding="utf-8", errors="replace") as handle:
                    for line_no, line in enumerate(handle, start=1):
                        if query_lower in line.lower():
                            matches.append(
                                (file_path, [(line_no, line.rstrip("\n")[:200])])
                            )
                            break
            except (OSError, UnicodeDecodeError):
                continue
            if len(matches) >= max(1, min(int(limit), 100)):
                break
        lines = [f"Content search for '{query}' in {target} ({len(matches)} file(s) with matches):"]
        for file_path, hits in matches:
            rel = os.path.relpath(file_path, target)
            lines.append(f"  {rel}:")
            for line_no, snippet in hits[:3]:
                lines.append(f"    L{line_no}: {snippet}")
        return "\n".join(lines)

    # ------------------------------------------------------------------ #
    # File info
    # ------------------------------------------------------------------ #
    def file_info(self, path: str) -> str:
        """Return detailed metadata for a file or directory."""
        target = self._guard(path)
        if not os.path.exists(target):
            raise FileSystemError(f"Path not found: {target}")
        stat = os.stat(target)
        is_dir = os.path.isdir(target)
        return (
            f"Path: {target}\n"
            f"Type: {'directory' if is_dir else 'file'}\n"
            f"Size: {stat.st_size:,} bytes ({round(stat.st_size / 1024, 1)} KB)\n"
            f"Modified: {datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()}\n"
            f"Created: {datetime.fromtimestamp(stat.st_ctime, tz=timezone.utc).isoformat()}\n"
            f"Permissions: {oct(stat.st_mode & 0o777)}\n"
            f"Owner UID: {stat.st_uid} | GID: {stat.st_gid}"
        )

    # ------------------------------------------------------------------ #
    # Watchers
    # ------------------------------------------------------------------ #
    def start_watcher(self, path: str, poll_seconds: float = 2.0) -> str:
        """Start polling a directory for changes (added/modified/deleted files)."""
        target = self._guard(path)
        if not os.path.isdir(target):
            raise FileSystemError(f"Not a directory: {target}")
        with self._watcher_lock:
            self._watcher_counter += 1
            watcher_id = f"watch_{self._watcher_counter}"
        self._watchers[watcher_id] = {
            "path": target,
            "poll_seconds": max(0.5, float(poll_seconds)),
            "last_state": self._snapshot(target),
            "active": True,
            "changes": [],
        }
        return f"Started file watcher '{watcher_id}' on {target} (polling every {poll_seconds}s)."

    def check_watcher(self, watcher_id: str) -> str:
        """Check a watcher for new changes since the last poll."""
        with self._watcher_lock:
            watcher = self._watchers.get(watcher_id)
        if not watcher:
            return f"Watcher '{watcher_id}' not found."
        target = watcher["path"]
        current = self._snapshot(target)
        previous = watcher["last_state"]
        changes: list[str] = []
        current_keys = {item["path"]: item for item in current}
        previous_keys = {item["path"]: item for item in previous}
        for path_key, item in current_keys.items():
            if path_key not in previous_keys:
                changes.append(f"ADDED: {item['rel']}")
            elif item["mtime"] != previous_keys[path_key]["mtime"] or item["size"] != previous_keys[path_key]["size"]:
                changes.append(f"MODIFIED: {item['rel']}")
        for path_key, item in previous_keys.items():
            if path_key not in current_keys:
                changes.append(f"DELETED: {item['rel']}")
        watcher["last_state"] = current
        watcher["changes"].extend(changes)
        if not changes:
            return f"Watcher '{watcher_id}': no changes since last check."
        recent = changes[-20:]
        return f"Watcher '{watcher_id}' changes ({len(changes)} total, showing last {len(recent)}):\n" + "\n".join(f"  {c}" for c in recent)

    def stop_watcher(self, watcher_id: str) -> str:
        """Stop and remove a file watcher."""
        with self._watcher_lock:
            if watcher_id not in self._watchers:
                return f"Watcher '{watcher_id}' not found."
            del self._watchers[watcher_id]
        return f"Stopped watcher '{watcher_id}'."

    def list_watchers(self) -> str:
        """List all active file watchers."""
        with self._watcher_lock:
            if not self._watchers:
                return "No active file watchers."
            lines = ["Active file watchers:"]
            for wid, w in self._watchers.items():
                lines.append(f"  {wid}: {w['path']} (poll {w['poll_seconds']}s, active={w['active']})")
            return "\n".join(lines)

    @staticmethod
    def _snapshot(path: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for name in os.listdir(path):
            full = os.path.join(path, name)
            try:
                stat = os.stat(full)
            except OSError:
                continue
            items.append(
                {
                    "path": full,
                    "rel": name,
                    "mtime": stat.st_mtime,
                    "size": stat.st_size,
                    "is_dir": os.path.isdir(full),
                }
            )
        return items


__all__ = ["FileSystemController", "FileSystemError"]
