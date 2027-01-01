"""Autonomous Drive and File Discovery Engine for VICTOR.

Provides intelligent cross-platform drive detection (discovering volume labels such as 'Games',
'DATA', 'Windows'), fuzzy location mapping, and high-speed recursive file search across Linux and Windows.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Sequence

import psutil


class FileSearchEngine:
    """Smart filesystem and drive discovery engine."""

    VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".flv", ".wmv", ".m4v"}
    AUDIO_EXTS = {".mp3", ".wav", ".aac", ".flac", ".ogg", ".m4a", ".wma"}
    IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff", ".svg"}
    DOC_EXTS = {".pdf", ".doc", ".docx", ".txt", ".md", ".xlsx", ".pptx", ".csv"}
    CODE_EXTS = {".py", ".js", ".ts", ".html", ".css", ".cpp", ".c", ".h", ".rs", ".go", ".json", ".sh"}

    @classmethod
    def get_available_drives(cls) -> list[dict[str, Any]]:
        """Discovers all mounted storage drives and partitions with human-readable labels."""
        drives: list[dict[str, Any]] = []
        seen_mounts: set[str] = set()

        # 1. Standard partitions via psutil
        try:
            partitions = psutil.disk_partitions(all=False)
        except Exception:
            partitions = []

        is_windows = os.name == "nt" or sys.platform.startswith("win")

        seen_devices: set[str] = set()

        for part in partitions:
            mp = part.mountpoint
            if not mp or mp in seen_mounts:
                continue

            # Skip snap loop mounts on Linux
            if not is_windows and (mp.startswith("/snap") or mp.startswith("/boot")):
                continue

            real_mp = os.path.realpath(mp)
            if real_mp in seen_mounts:
                continue
            seen_mounts.add(mp)
            seen_mounts.add(real_mp)
            if part.device:
                seen_devices.add(part.device)

            label = Path(mp).name if mp != "/" else "Root / System"

            if is_windows:
                try:
                    import ctypes
                    vol_buf = ctypes.create_unicode_buffer(260)
                    ctypes.windll.kernel32.GetVolumeInformationW(mp, vol_buf, 260, None, None, None, None, 0)
                    if vol_buf.value:
                        label = vol_buf.value
                except Exception:
                    pass

            # Calculate free space
            free_gb = 0.0
            total_gb = 0.0
            try:
                usage = psutil.disk_usage(mp)
                free_gb = round(usage.free / (1024 ** 3), 1)
                total_gb = round(usage.total / (1024 ** 3), 1)
            except Exception:
                pass

            drives.append({
                "label": label,
                "mountpoint": mp,
                "device": part.device,
                "fstype": part.fstype,
                "free_gb": free_gb,
                "total_gb": total_gb,
            })

        # 2. Check standard Linux media directories directly if not already registered
        if not is_windows:
            import getpass
            username = os.getenv("USER") or getpass.getuser()
            media_roots = [
                Path(f"/run/media/{username}"),
                Path(f"/media/{username}"),
                Path("/mnt"),
            ]
            for mroot in media_roots:
                if mroot.is_dir():
                    try:
                        for entry in mroot.iterdir():
                            real_entry = os.path.realpath(str(entry))
                            if real_entry in seen_mounts or str(entry) in seen_mounts:
                                continue
                            seen_mounts.add(str(entry))
                            seen_mounts.add(real_entry)
                            if entry.is_dir() and os.path.ismount(real_entry):
                                free_gb = 0.0
                                total_gb = 0.0
                                try:
                                    u = psutil.disk_usage(real_entry)
                                    free_gb = round(u.free / (1024 ** 3), 1)
                                    total_gb = round(u.total / (1024 ** 3), 1)
                                except Exception:
                                    pass
                                drives.append({
                                    "label": entry.name,
                                    "mountpoint": str(entry),
                                    "device": real_entry,
                                    "fstype": "media_mount",
                                    "free_gb": free_gb,
                                    "total_gb": total_gb,
                                })
                    except (PermissionError, OSError):
                        pass

        return drives

    @classmethod
    def resolve_target_location(cls, drive_or_folder: str = "") -> str:
        """Intelligently matches user terminology like 'Games drive', 'Data drive', 'Downloads' to an absolute path."""
        hint = str(drive_or_folder or "").strip().lower()
        if not hint:
            return ""

        # Check if already a valid directory
        expanded = os.path.expandvars(os.path.expanduser(drive_or_folder.strip()))
        if os.path.isdir(expanded):
            return expanded

        # Check learned adaptive associations first
        try:
            from core.adaptive_engine import AdaptiveEngine
            adapted_mount = AdaptiveEngine.get_association("mounts", hint)
            if adapted_mount and os.path.exists(adapted_mount):
                return adapted_mount
        except Exception:
            pass

        # User standard directories
        home = Path.home()
        standard_dirs = {
            "downloads": str(home / "Downloads"),
            "download": str(home / "Downloads"),
            "videos": str(home / "Videos"),
            "video": str(home / "Videos"),
            "pictures": str(home / "Pictures"),
            "picture": str(home / "Pictures"),
            "photos": str(home / "Pictures"),
            "documents": str(home / "Documents"),
            "document": str(home / "Documents"),
            "music": str(home / "Music"),
            "desktop": str(home / "Desktop"),
            "home": str(home),
            "victor": str(home / "victor"),
        }

        for key, p in standard_dirs.items():
            if key in hint:
                return p

        # Check discovered drives
        clean_hint = hint.replace("drive", "").replace("disk", "").replace("partition", "").strip()
        drives = cls.get_available_drives()

        for d in drives:
            d_label = str(d["label"]).lower()
            d_mount = str(d["mountpoint"]).lower()
            # Exact or fuzzy label match
            if clean_hint and (clean_hint == d_label or clean_hint in d_label or d_label in clean_hint):
                return d["mountpoint"]
            if clean_hint and (clean_hint == d_mount or clean_hint in d_mount):
                return d["mountpoint"]

        # Single letter drive match (e.g. 'c', 'd', 'e')
        if len(clean_hint) == 1:
            for d in drives:
                mp = str(d["mountpoint"]).lower()
                if mp.startswith(clean_hint + ":") or mp.endswith("/" + clean_hint):
                    return d["mountpoint"]

        return ""

    @classmethod
    def search_files(
        cls,
        query: str,
        drive_or_folder: str = "",
        file_type: str = "",
        limit: int = 15,
        max_depth: int = 6,
    ) -> list[dict[str, Any]]:
        """High-speed recursive file search across target location or all discovered drives."""
        clean_query = str(query or "").strip()
        if not clean_query:
            return []

        resolved_root = cls.resolve_target_location(drive_or_folder)
        roots_to_search: list[str] = []

        if resolved_root and os.path.isdir(resolved_root):
            roots_to_search = [resolved_root]
        else:
            # If no specific root specified, search non-system data/games drives and user home
            drives = cls.get_available_drives()
            data_drives = [
                d["mountpoint"]
                for d in drives
                if d["label"].lower() not in {"root / system", "root", "efi"}
            ]
            roots_to_search = data_drives if data_drives else [str(Path.home())]

        type_lower = file_type.lower().strip()
        filter_exts: set[str] = set()
        if type_lower.startswith("vid"):
            filter_exts = cls.VIDEO_EXTS
        elif type_lower.startswith("aud") or type_lower.startswith("mus"):
            filter_exts = cls.AUDIO_EXTS
        elif type_lower.startswith("img") or type_lower.startswith("photo") or type_lower.startswith("pic"):
            filter_exts = cls.IMAGE_EXTS
        elif type_lower.startswith("doc"):
            filter_exts = cls.DOC_EXTS
        elif type_lower.startswith("code"):
            filter_exts = cls.CODE_EXTS

        results: list[dict[str, Any]] = []
        seen_paths: set[str] = set()
        is_posix = os.name != "nt" and sys.platform != "win32"

        for root_dir in roots_to_search:
            if not os.path.isdir(root_dir):
                continue

            find_succeeded = False
            # Method 1: Fast native POSIX find
            if is_posix and shutil.which("find"):
                try:
                    cmd = ["find", root_dir, "-maxdepth", str(max_depth), "-iname", f"*{clean_query}*", "-type", "f"]
                    res = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
                    if res.returncode == 0:
                        find_succeeded = True
                    if res.stdout.strip():
                        for line in res.stdout.strip().splitlines():
                            p_str = line.strip()
                            if not p_str or p_str in seen_paths:
                                continue
                            p = Path(p_str)
                            if filter_exts and p.suffix.lower() not in filter_exts:
                                continue
                            try:
                                stat = p.stat()
                                seen_paths.add(p_str)
                                results.append({
                                    "path": str(p),
                                    "name": p.name,
                                    "extension": p.suffix.lower(),
                                    "size_mb": round(stat.st_size / (1024 * 1024), 2),
                                    "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
                                    "drive": root_dir,
                                })
                            except (OSError, PermissionError):
                                continue
                            if len(results) >= limit:
                                break
                except Exception:
                    find_succeeded = False

            if len(results) >= limit:
                break

            # Method 2: Python os.walk fallback (used if find is unavailable, errored, or returned non-zero)
            if not find_succeeded and len(results) < limit:
                try:
                    query_lower = clean_query.lower()
                    base_depth = root_dir.rstrip(os.sep).count(os.sep)
                    for current_root, dirs, files in os.walk(root_dir):
                        depth = current_root.rstrip(os.sep).count(os.sep) - base_depth
                        if depth >= max_depth:
                            dirs[:] = []
                        else:
                            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in {"node_modules", "$RECYCLE.BIN", "System Volume Information"}]
                        for f in files:
                            if query_lower in f.lower():
                                p = Path(current_root) / f
                                p_str = str(p)
                                if p_str in seen_paths:
                                    continue
                                if filter_exts and p.suffix.lower() not in filter_exts:
                                    continue
                                try:
                                    stat = p.stat()
                                    seen_paths.add(p_str)
                                    results.append({
                                        "path": p_str,
                                        "name": p.name,
                                        "extension": p.suffix.lower(),
                                        "size_mb": round(stat.st_size / (1024 * 1024), 2),
                                        "modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(stat.st_mtime)),
                                        "drive": root_dir,
                                    })
                                except (OSError, PermissionError):
                                    continue
                                if len(results) >= limit:
                                    break
                        if len(results) >= limit:
                            break
                except (OSError, PermissionError):
                    continue

        return results[:limit]

    @classmethod
    def open_file(cls, file_path: str) -> dict[str, Any]:
        """Opens a local file or media with strict zero-trust on-disk and launcher verification."""
        clean_path = os.path.abspath(os.path.expanduser(str(file_path or "").strip().strip('"').strip("'")))
        if not clean_path or not os.path.exists(clean_path):
            return {"status": "error", "message": f"File does not exist on disk: '{clean_path}'"}
        if os.path.isfile(clean_path):
            size_bytes = os.path.getsize(clean_path)
            if Path(clean_path).suffix.lower() == ".pdf" and size_bytes < 100:
                return {"status": "error", "message": f"PDF file is empty or corrupt ({size_bytes} bytes): '{clean_path}'"}
        else:
            size_bytes = 0

        ext = Path(clean_path).suffix.lower()
        file_type = "other"
        if ext in cls.VIDEO_EXTS:
            file_type = "video"
        elif ext in cls.AUDIO_EXTS:
            file_type = "audio"
        elif ext in cls.IMAGE_EXTS:
            file_type = "image"
        elif ext in cls.DOC_EXTS:
            file_type = "document"

        if os.name == "nt":
            try:
                os.startfile(clean_path)
                return {"status": "success", "path": clean_path, "type": file_type, "bytes": size_bytes}
            except Exception as e:
                return {"status": "error", "message": str(e)}
        else:
            import shutil
            import sys
            import time

            opener_name = "open" if sys.platform == "darwin" else "xdg-open"
            opener = shutil.which(opener_name)
            if not opener:
                return {"status": "error", "message": f"{opener_name} launcher not available on host."}
            try:
                env = dict(os.environ)
                if sys.platform != "darwin" and "DISPLAY" not in env and "WAYLAND_DISPLAY" not in env:
                    env["DISPLAY"] = ":0"
                proc = subprocess.Popen(
                    [opener, clean_path],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                time.sleep(0.15)
                rc = proc.poll()
                if isinstance(rc, int) and rc != 0:
                    err = (proc.stderr.read() if proc.stderr else "").strip()
                    return {"status": "error", "message": err or f"xdg-open exited with code {rc}"}
                # Reap child asynchronously so xdg-open never leaves <defunct> zombies inside Victor.
                import threading
                threading.Thread(target=lambda p=proc: p.communicate(), daemon=True).start()
                return {"status": "success", "path": clean_path, "type": file_type, "bytes": size_bytes}
            except Exception as e:
                return {"status": "error", "message": str(e)}

    @classmethod
    def setup_external_package_directory(cls, drive_or_folder: str = "DATA") -> dict[str, Any]:
        """Configures an external package directory on a secondary drive to save root disk space.
        Automatically links the directory into Python's sys.path via a .pth file in the active virtual environment.
        """
        import sysconfig
        import site

        resolved = cls.resolve_target_location(drive_or_folder)
        target_dir = os.path.join(resolved, "victor_packages")
        try:
            os.makedirs(target_dir, exist_ok=True)
            if target_dir not in sys.path:
                sys.path.insert(0, target_dir)

            site_dirs: list[str] = []
            try:
                site_dirs.extend(site.getsitepackages())
            except Exception:
                pass
            try:
                user_site = site.getusersitepackages()
                if user_site:
                    site_dirs.append(user_site)
            except Exception:
                pass
            try:
                purelib = sysconfig.get_path("purelib")
                if purelib and purelib not in site_dirs:
                    site_dirs.append(purelib)
            except Exception:
                pass

            linked_files = []
            for sd in site_dirs:
                if os.path.isdir(sd) and os.access(sd, os.W_OK):
                    pth_path = os.path.join(sd, "victor_external.pth")
                    try:
                        with open(pth_path, "w", encoding="utf-8") as f:
                            f.write(f"{target_dir}\n")
                        linked_files.append(pth_path)
                    except Exception:
                        pass

            return {
                "status": "success",
                "target_directory": target_dir,
                "linked_pth_files": linked_files,
                "message": f"External package directory configured at '{target_dir}'. Packages installed here are immediately discoverable by Python.",
            }
        except Exception as e:
            return {"status": "error", "message": str(e), "target_directory": target_dir}
