"""Adaptive multi-monitor screen streamer with diff gating, drop-oldest buffer, and blackout zones."""

from __future__ import annotations

import collections
import io
import os
import platform
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

try:
    import numpy as np  # type: ignore
except ImportError:  # pragma: no cover
    np = None  # type: ignore

try:
    import cv2  # type: ignore
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore


DEFAULT_BLACKOUT_PATTERNS = (
    "1password",
    "bitwarden",
    "keepass",
    "lastpass",
    "dashlane",
    "keychain",
    "proton pass",
    "incognito",
    "inprivate",
    "private browsing",
    "sign in",
    "password",
    "bank",
    "wallet",
    "metamask",
    "coinbase",
    "paypal",
    "stripe dashboard",
    "lock screen",
)


@dataclass(frozen=True)
class ScreenFrame:
    data: bytes
    mime_type: str
    monitor_index: int
    left: int
    top: int
    width: int
    height: int
    diff_ratio: float
    timestamp: float
    blacked_out: bool = False
    blackout_reason: str = ""


class BlackoutZonePolicy:
    """Prevents sensitive windows from streaming to cloud vision models."""

    def __init__(self, extra_patterns: list[str] | tuple[str, ...] | None = None) -> None:
        env_raw = os.getenv("VICTOR_BLACKOUT_PATTERNS", "").strip()
        env_patterns = [p.strip().lower() for p in env_raw.split(",") if p.strip()]
        custom = [p.strip().lower() for p in (extra_patterns or ()) if p and p.strip()]
        self.enabled = os.getenv("VICTOR_DISABLE_BLACKOUT", "").strip() != "1"
        self.patterns = tuple(dict.fromkeys((*DEFAULT_BLACKOUT_PATTERNS, *env_patterns, *custom)))

    def check_window_title(self, title: str) -> tuple[bool, str]:
        """Return ``(is_sensitive, matched_pattern)`` for an active window title."""
        if not self.enabled:
            return False, ""
        low = (title or "").strip().lower()
        if not low:
            return False, ""
        for pat in self.patterns:
            if pat in low:
                return True, pat
        return False, ""


def _frame_diff_ratio(prev_thumb: Any, cur_thumb: Any) -> float:
    """Compute normalized [0..1] difference between two tiny grayscale thumbnails."""
    if prev_thumb is None or cur_thumb is None:
        return 1.0
    if np is not None and isinstance(prev_thumb, np.ndarray) and isinstance(cur_thumb, np.ndarray):
        if prev_thumb.shape != cur_thumb.shape:
            return 1.0
        if cv2 is not None:
            diff = cv2.absdiff(prev_thumb, cur_thumb)
            changed = int(np.count_nonzero(diff >= 18))
            return float(changed) / float(diff.size or 1)
        diff = np.abs(prev_thumb.astype(np.int16) - cur_thumb.astype(np.int16))
        changed = int(np.count_nonzero(diff >= 18))
        return float(changed) / float(diff.size or 1)
    if len(prev_thumb) != len(cur_thumb) or not cur_thumb:
        return 1.0
    changed = sum(1 for a, b in zip(prev_thumb, cur_thumb) if abs(a - b) >= 18)
    return changed / float(len(cur_thumb))


def _make_thumb_from_bytes(jpeg_bytes: bytes, thumb_w: int = 160, thumb_h: int = 90) -> Any:
    """Build a small grayscale signature from encoded bytes (cv2 -> PIL -> byte bucket)."""
    if cv2 is not None and np is not None:
        try:
            arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
            if img is not None:
                return cv2.resize(img, (thumb_w, thumb_h), interpolation=cv2.INTER_AREA)
        except Exception:
            pass
    try:
        from PIL import Image  # type: ignore
        with Image.open(io.BytesIO(jpeg_bytes)) as im:
            small = im.convert("L").resize((thumb_w, thumb_h))
            if np is not None:
                return np.asarray(small, dtype=np.uint8)
            return small.tobytes()
    except Exception:
        pass
    # Last-resort deterministic byte fingerprint (length-uniform 256 buckets)
    if not jpeg_bytes:
        return b""
    step = max(1, len(jpeg_bytes) // 256)
    return bytes(jpeg_bytes[i] for i in range(0, len(jpeg_bytes), step))[:256]


class AdaptiveScreenStreamer:
    """Adaptive diff-gated screen capture engine with multi-monitor and blackout support.

    Idle screen -> low heartbeat FPS (default 0.2 FPS, saving quota/bandwidth).
    Screen changing or agent actively acting -> bursts up to ``max_fps`` (default 3.0 FPS).
    Uses a drop-oldest ring buffer (``maxlen=2``) so stale frames never queue up.
    """

    def __init__(
        self,
        *,
        idle_fps: float = 0.2,
        active_fps: float | None = None,
        diff_threshold: float = 0.015,
        max_width: int = 1280,
        jpeg_quality: int = 62,
        monitor_index: int = 1,
        blackout_policy: BlackoutZonePolicy | None = None,
        active_window_provider: Callable[[], str] | None = None,
        capture_fn: Callable[[int], tuple[bytes, int, int, int, int]] | None = None,
    ) -> None:
        env_max = os.getenv("VICTOR_SCREEN_MAX_FPS", "").strip()
        try:
            configured_active = float(active_fps if active_fps is not None else (env_max or "3.0"))
        except ValueError:
            configured_active = 3.0
        self.idle_fps = max(0.05, min(1.0, float(idle_fps)))
        self.active_fps = max(self.idle_fps, min(10.0, configured_active))
        self.diff_threshold = max(0.001, min(0.5, float(diff_threshold)))
        self.max_width = max(480, int(max_width))
        self.jpeg_quality = max(30, min(95, int(jpeg_quality)))
        self.monitor_index = max(0, int(monitor_index))
        self.blackout_policy = blackout_policy or BlackoutZonePolicy()
        self.active_window_provider = active_window_provider
        self._capture_fn = capture_fn
        self._last_thumb: Any = None
        self._last_send_time = 0.0
        self._boost_until = 0.0
        self._buffer: collections.deque[ScreenFrame] = collections.deque(maxlen=2)
        self._lock = threading.Lock()
        self.last_blackout_reason = ""
        self._dxcam: Any | None = None
        self._init_fast_backend()

    def _init_fast_backend(self) -> None:
        if self._capture_fn is not None:
            return
        if platform.system() == "Windows":
            try:
                import dxcam  # type: ignore
                self._dxcam = dxcam.create(output_color="RGB")
            except Exception:
                self._dxcam = None

    def boost_activity(self, seconds: float = 4.0, *, now: float | None = None) -> None:
        """Temporarily run at active FPS right after user speech or a UI action."""
        base = time.monotonic() if now is None else now
        self._boost_until = max(self._boost_until, base + max(0.5, float(seconds)))

    def next_poll_interval(self, now: float | None = None) -> float:
        ts = time.monotonic() if now is None else now
        fps = self.active_fps if ts < self._boost_until else max(1.0, self.active_fps * 0.5)
        return 1.0 / max(0.2, fps)

    def list_monitors(self) -> list[dict[str, Any]]:
        """Enumerate monitors with virtual-desktop offsets."""
        try:
            import mss  # type: ignore
            with mss.MSS() as sct:
                return [
                    {
                        "index": idx,
                        "is_virtual_all": idx == 0,
                        "left": int(m["left"]),
                        "top": int(m["top"]),
                        "width": int(m["width"]),
                        "height": int(m["height"]),
                    }
                    for idx, m in enumerate(sct.monitors)
                ]
        except Exception:
            return [{"index": 0, "is_virtual_all": True, "left": 0, "top": 0, "width": 1920, "height": 1080}]

    def select_monitor(self, index: int) -> int:
        self.monitor_index = max(0, int(index))
        self._last_thumb = None
        return self.monitor_index

    def _capture_raw(self, monitor_index: int) -> tuple[bytes, int, int, int, int] | None:
        if self._capture_fn is not None:
            return self._capture_fn(monitor_index)

        # 1. Windows DXGI Desktop Duplication (ultra-fast)
        if self._dxcam is not None:
            try:
                frame = self._dxcam.grab()
                if frame is not None:
                    h, w = frame.shape[:2]
                    if w > self.max_width:
                        scale = self.max_width / float(w)
                        nh = max(1, int(round(h * scale)))
                        if cv2 is not None:
                            frame = cv2.resize(frame, (self.max_width, nh), interpolation=cv2.INTER_AREA)
                    if cv2 is not None:
                        bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
                        ok, enc = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality])
                        if ok:
                            return enc.tobytes(), 0, 0, int(w), int(h)
            except Exception:
                pass

        # 2. Linux native Wayland wlroots fallback (grim)
        if platform.system() == "Linux" and os.getenv("WAYLAND_DISPLAY") and shutil.which("grim"):
            try:
                proc = subprocess.run(
                    ["grim", "-t", "jpeg", "-q", str(self.jpeg_quality), "-"],
                    capture_output=True,
                    timeout=3.0,
                )
                if proc.returncode == 0 and proc.stdout:
                    return proc.stdout, 0, 0, 0, 0
            except Exception:
                pass

        # 3. Cross-platform mss (thread-safe on worker thread; avoid Qt grabWindow off GUI thread)
        try:
            import mss  # type: ignore
            from PIL import Image  # type: ignore
            with mss.MSS() as sct:
                idx = monitor_index if (0 <= monitor_index < len(sct.monitors)) else (1 if len(sct.monitors) > 1 else 0)
                mon = sct.monitors[idx]
                raw = sct.grab(mon)
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                if img.width > self.max_width:
                    nh = max(1, int(round(img.height * (self.max_width / float(img.width)))))
                    img = img.resize((self.max_width, nh))
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=self.jpeg_quality, optimize=False)
                return buf.getvalue(), int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"])
        except Exception:
            pass

        # 4. PIL ImageGrab fallback
        try:
            from PIL import ImageGrab  # type: ignore
            img = ImageGrab.grab()
            w, h = img.size
            if w > self.max_width:
                nh = max(1, int(round(h * (self.max_width / float(w)))))
                img = img.resize((self.max_width, nh))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=self.jpeg_quality, optimize=False)
            return buf.getvalue(), 0, 0, int(w), int(h)
        except Exception:
            return None

    def capture_roi(self, left: int, top: int, width: int, height: int) -> bytes | None:
        """Capture a high-resolution crop on demand for small UI controls or dense text."""
        if width <= 0 or height <= 0:
            return None
        try:
            import mss  # type: ignore
            from PIL import Image  # type: ignore
            region = {"left": int(left), "top": int(top), "width": int(width), "height": int(height)}
            with mss.MSS() as sct:
                raw = sct.grab(region)
                img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
                buf = io.BytesIO()
                img.save(buf, format="JPEG", quality=85)
                return buf.getvalue()
        except Exception:
            return None

    def poll_frame(self, *, force: bool = False, now: float | None = None) -> ScreenFrame | None:
        """Capture a frame and emit it only when changed, boosted, or heartbeat due.

        Returns ``None`` if unchanged & heartbeat not yet due, or if capture failed.
        Sensitive windows trigger a blackout result (``data=b""``, ``blacked_out=True``).
        """
        ts = time.monotonic() if now is None else now
        if self.active_window_provider is not None:
            try:
                title = self.active_window_provider() or ""
            except Exception:
                title = ""
            blocked, pattern = self.blackout_policy.check_window_title(title)
            if blocked:
                self.last_blackout_reason = pattern
                return ScreenFrame(
                    data=b"",
                    mime_type="image/jpeg",
                    monitor_index=self.monitor_index,
                    left=0,
                    top=0,
                    width=0,
                    height=0,
                    diff_ratio=0.0,
                    timestamp=ts,
                    blacked_out=True,
                    blackout_reason=pattern,
                )
        self.last_blackout_reason = ""

        captured = self._capture_raw(self.monitor_index)
        if not captured:
            return None
        data, left, top, width, height = captured
        thumb = _make_thumb_from_bytes(data)
        diff_ratio = _frame_diff_ratio(self._last_thumb, thumb)

        elapsed = ts - self._last_send_time
        heartbeat_due = elapsed >= (1.0 / self.idle_fps)
        min_active_gap = 1.0 / self.active_fps
        changed = diff_ratio >= self.diff_threshold

        if not force:
            if elapsed < min_active_gap:
                return None
            if not changed and not heartbeat_due and ts >= self._boost_until:
                return None

        self._last_thumb = thumb
        self._last_send_time = ts
        if changed:
            self.boost_activity(2.5, now=ts)

        frame = ScreenFrame(
            data=data,
            mime_type="image/jpeg",
            monitor_index=self.monitor_index,
            left=left,
            top=top,
            width=width,
            height=height,
            diff_ratio=diff_ratio,
            timestamp=ts,
        )
        with self._lock:
            self._buffer.append(frame)  # drop-oldest ring buffer (maxlen=2)
        return frame

    def latest_frame(self) -> ScreenFrame | None:
        with self._lock:
            return self._buffer[-1] if self._buffer else None
