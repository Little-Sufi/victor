"""Real-time file system change monitoring for VICTOR."""

from __future__ import annotations

import os
import threading
import time
from typing import Any, Callable

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
    _HAS_WATCHDOG = True
except ImportError:
    _HAS_WATCHDOG = False


class FileChangeHandler(FileSystemEventHandler if _HAS_WATCHDOG else object):
    def __init__(self, callback: Callable[[str, str, str], None]) -> None:
        self.callback = callback

    def _emit(self, event_type: str, path: str) -> None:
        try:
            self.callback(event_type, path, "")
        except Exception:
            pass

    if _HAS_WATCHDOG:
        def on_created(self, event):
            if not event.is_directory:
                self._emit("created", event.src_path)

        def on_modified(self, event):
            if not event.is_directory:
                self._emit("modified", event.src_path)

        def on_deleted(self, event):
            if not event.is_directory:
                self._emit("deleted", event.src_path)

        def on_moved(self, event):
            if not event.is_directory:
                self._emit("moved", f"{event.src_path} -> {event.dest_path}")


class FileWatcher:
    def __init__(self) -> None:
        self._observer: Any = None
        self._handlers: dict[str, Any] = {}
        self._events: list[dict[str, str]] = []
        self._lock = threading.RLock()
        self._poll_thread: threading.Thread | None = None
        self._poll_stop = threading.Event()
        self._poll_dirs: dict[str, dict[str, Any]] = {}

    def start(self, path: str, callback: Callable[[str, str, str], None] | None = None) -> str:
        target = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(target):
            raise ValueError(f"Not a directory: {target}")
        watcher_id = f"fw_{len(self._handlers) + 1}"
        cb = callback or (lambda et, p, _: self._record(et, p))
        if _HAS_WATCHDOG:
            handler = FileChangeHandler(cb)
            if self._observer is None:
                self._observer = Observer()
                self._observer.start()
            self._observer.schedule(handler, target, recursive=True)
            self._handlers[watcher_id] = {"path": target, "type": "watchdog", "handler": handler}
        else:
            self._poll_dirs[watcher_id] = {
                "path": target,
                "callback": cb,
                "state": self._snapshot(target),
            }
            self._ensure_poll_thread()
        return f"File watcher '{watcher_id}' started on {target}."

    def _record(self, event_type: str, path: str) -> None:
        with self._lock:
            self._events.append({"type": event_type, "path": path, "time": time.strftime("%H:%M:%S")})
            if len(self._events) > 500:
                self._events = self._events[-500:]

    def _snapshot(self, path: str) -> dict[str, float]:
        state: dict[str, float] = {}
        for root, _dirs, files in os.walk(path):
            for name in files:
                full = os.path.join(root, name)
                try:
                    state[full] = os.path.getmtime(full)
                except OSError:
                    pass
        return state

    def _ensure_poll_thread(self) -> None:
        if self._poll_thread and self._poll_thread.is_alive():
            return
        self._poll_stop.clear()
        self._poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._poll_thread.start()

    def _poll_loop(self) -> None:
        while not self._poll_stop.wait(1.0):
            with self._lock:
                dirs = dict(self._poll_dirs)
            for wid, info in dirs.items():
                try:
                    current = self._snapshot(info["path"])
                    previous = info["state"]
                    for path, mtime in current.items():
                        if path not in previous:
                            info["callback"]("created", path, "")
                        elif previous.get(path) != mtime:
                            info["callback"]("modified", path, "")
                    for path in previous:
                        if path not in current:
                            info["callback"]("deleted", path, "")
                    info["state"] = current
                except Exception:
                    pass

    def poll_events(self, limit: int = 50) -> str:
        with self._lock:
            events = list(self._events[-limit:])
        if not events:
            return "No file change events recorded."
        lines = [f"Recent file change events ({len(events)}):"]
        for ev in events:
            lines.append(f"  [{ev['time']}] {ev['type'].upper()}: {ev['path']}")
        return "\n".join(lines)

    def stop(self, watcher_id: str | None = None) -> str:
        if watcher_id:
            if _HAS_WATCHDOG and watcher_id in self._handlers:
                entry = self._handlers.pop(watcher_id)
                try:
                    self._observer.unschedule(entry["handler"])
                except Exception:
                    pass
                return f"Watcher '{watcher_id}' stopped."
            if not _HAS_WATCHDOG and watcher_id in self._poll_dirs:
                del self._poll_dirs[watcher_id]
                return f"Watcher '{watcher_id}' stopped."
            return f"Watcher '{watcher_id}' not found."
        if _HAS_WATCHDOG and self._observer:
            self._observer.stop()
            self._observer = None
            self._handlers.clear()
        self._poll_stop.set()
        self._poll_dirs.clear()
        return "All file watchers stopped."

    def close(self) -> None:
        self.stop()


__all__ = ["FileWatcher", "FileChangeHandler"]
