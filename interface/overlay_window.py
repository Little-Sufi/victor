"""Transparent click-through annotation overlay & virtual agent cursor (Qt + headless state model)."""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any


class OverlayState:
    """Thread-safe model of pointers, drawings, pinned notes, and the virtual AI cursor.

    Works completely headless for testing; ``AnnotationOverlayWindow`` renders
    this state live on desktop monitors when PySide6 is installed.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._items: dict[str, dict[str, Any]] = {}
        self._cursor: dict[str, Any] = {
            "visible": False,
            "x": 0.0,
            "y": 0.0,
            "state": "idle",
            "label": "",
            "updated_at": 0.0,
        }

    def _prune_locked(self, now: float) -> None:
        expired = [
            item_id
            for item_id, item in self._items.items()
            if item.get("expires_at") is not None and now >= float(item["expires_at"])
        ]
        for item_id in expired:
            del self._items[item_id]

    def point(
        self,
        x: float,
        y: float,
        *,
        label: str = "",
        color: str = "#38bdf8",
        ttl_s: float = 6.0,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        item_id = f"pt_{uuid.uuid4().hex[:8]}"
        item = {
            "id": item_id,
            "kind": "point",
            "x": float(x),
            "y": float(y),
            "label": (label or "").strip()[:120],
            "color": color or "#38bdf8",
            "created_at": ts,
            "expires_at": ts + max(0.5, float(ttl_s)) if ttl_s > 0 else None,
        }
        with self._lock:
            self._prune_locked(ts)
            self._items[item_id] = item
        return dict(item)

    def draw(
        self,
        shape: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        *,
        color: str = "#a78bfa",
        label: str = "",
        ttl_s: float = 8.0,
        now: float | None = None,
    ) -> dict[str, Any]:
        kind = (shape or "circle").strip().lower()
        if kind not in {"circle", "rect", "arrow"}:
            kind = "circle"
        ts = time.monotonic() if now is None else now
        item_id = f"dr_{uuid.uuid4().hex[:8]}"
        item = {
            "id": item_id,
            "kind": kind,
            "x1": float(x1),
            "y1": float(y1),
            "x2": float(x2),
            "y2": float(y2),
            "color": color or "#a78bfa",
            "label": (label or "").strip()[:120],
            "created_at": ts,
            "expires_at": ts + max(0.5, float(ttl_s)) if ttl_s > 0 else None,
        }
        with self._lock:
            self._prune_locked(ts)
            self._items[item_id] = item
        return dict(item)

    def note(
        self,
        x: float,
        y: float,
        text: str,
        *,
        fg_color: str = "#f8fafc",
        bg_color: str = "rgba(15, 23, 42, 0.90)",
        pinned: bool = True,
        ttl_s: float = 0.0,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        item_id = f"nt_{uuid.uuid4().hex[:8]}"
        item = {
            "id": item_id,
            "kind": "note",
            "x": float(x),
            "y": float(y),
            "text": (text or "").strip()[:500],
            "fg_color": fg_color or "#f8fafc",
            "bg_color": bg_color or "rgba(15, 23, 42, 0.90)",
            "pinned": bool(pinned),
            "dismissible": True,
            "created_at": ts,
            "expires_at": None if (pinned and ttl_s <= 0) else ts + max(1.0, float(ttl_s or 12.0)),
        }
        with self._lock:
            self._prune_locked(ts)
            self._items[item_id] = item
        return dict(item)

    def set_cursor(
        self,
        x: float,
        y: float,
        *,
        state: str = "moving",
        label: str = "VICTOR",
        visible: bool = True,
        now: float | None = None,
    ) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        st = (state or "moving").strip().lower()
        if st not in {"idle", "moving", "clicking", "typing", "paused"}:
            st = "moving"
        with self._lock:
            self._cursor = {
                "visible": bool(visible),
                "x": float(x),
                "y": float(y),
                "state": st,
                "label": (label or "VICTOR").strip()[:40],
                "updated_at": ts,
            }
            return dict(self._cursor)

    def clear(self, item_id: str | None = None) -> int:
        with self._lock:
            if item_id:
                existed = 1 if self._items.pop(item_id, None) is not None else 0
                return existed
            count = len(self._items)
            self._items.clear()
            self._cursor["visible"] = False
            return count

    def snapshot(self, *, now: float | None = None) -> dict[str, Any]:
        ts = time.monotonic() if now is None else now
        with self._lock:
            self._prune_locked(ts)
            return {
                "items": [dict(v) for v in self._items.values()],
                "cursor": dict(self._cursor),
            }


def create_qt_overlay_window(state: OverlayState) -> Any | None:
    """Create a transparent click-through PySide6 overlay window when Qt is installed."""
    try:
        from PySide6.QtCore import QPointF, QRectF, Qt, QTimer  # type: ignore
        from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication, QPainter, QPen, QPolygonF  # type: ignore
        from PySide6.QtWidgets import QWidget  # type: ignore
    except ImportError:
        return None

    class AnnotationOverlayWindow(QWidget):
        def __init__(self, overlay_state: OverlayState) -> None:
            super().__init__()
            self._state = overlay_state
            self.setWindowFlags(
                Qt.FramelessWindowHint
                | Qt.WindowStaysOnTopHint
                | Qt.Tool
                | Qt.WindowTransparentForInput
            )
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            self.setAttribute(Qt.WA_NoSystemBackground, True)
            screen = QGuiApplication.primaryScreen()
            if screen is not None:
                self.setGeometry(screen.virtualGeometry())
            self._timer = QTimer(self)
            self._timer.setInterval(33)
            self._timer.timeout.connect(self.update)
            self._timer.start()

        def paintEvent(self, _event) -> None:
            snap = self._state.snapshot()
            items = snap["items"]
            cursor = snap["cursor"]
            if not items and not cursor.get("visible"):
                return
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing, True)
            w, h = float(self.width()), float(self.height())

            def _pt(xv: float, yv: float) -> QPointF:
                px = xv * w if 0.0 <= xv <= 1.0 else xv
                py = yv * h if 0.0 <= yv <= 1.0 else yv
                return QPointF(px, py)

            for item in items:
                col = QColor(item.get("color", "#38bdf8"))
                kind = item.get("kind")
                if kind == "point":
                    c = _pt(item["x"], item["y"])
                    pen = QPen(col, 3.0)
                    painter.setPen(pen)
                    painter.setBrush(QColor(col.red(), col.green(), col.blue(), 42))
                    painter.drawEllipse(c, 22, 22)
                    painter.drawEllipse(c, 6, 6)
                    if item.get("label"):
                        painter.setFont(QFont("Segoe UI", 10, QFont.DemiBold))
                        painter.drawText(QPointF(c.x() + 26, c.y() + 4), item["label"])
                elif kind in {"circle", "rect"}:
                    p1 = _pt(item["x1"], item["y1"])
                    p2 = _pt(item["x2"], item["y2"])
                    rect = QRectF(p1, p2).normalized()
                    painter.setPen(QPen(col, 3.0))
                    painter.setBrush(Qt.NoBrush)
                    if kind == "circle":
                        painter.drawEllipse(rect)
                    else:
                        painter.drawRoundedRect(rect, 8, 8)
                elif kind == "arrow":
                    p1 = _pt(item["x1"], item["y1"])
                    p2 = _pt(item["x2"], item["y2"])
                    painter.setPen(QPen(col, 3.5))
                    painter.drawLine(p1, p2)
                elif kind == "note":
                    pos = _pt(item["x"], item["y"])
                    box = QRectF(pos.x(), pos.y(), 240, 64)
                    painter.setPen(QPen(QColor("#38bdf8"), 1.5))
                    painter.setBrush(QColor(15, 23, 42, 225))
                    painter.drawRoundedRect(box, 12, 12)
                    painter.setPen(QColor(item.get("fg_color", "#f8fafc")))
                    painter.setFont(QFont("Segoe UI", 10))
                    painter.drawText(box.adjusted(12, 8, -20, -8), Qt.TextWordWrap, item.get("text", ""))

            if cursor.get("visible"):
                c = _pt(cursor["x"], cursor["y"])
                palette = {
                    "moving": "#38bdf8",
                    "clicking": "#34d399",
                    "typing": "#a78bfa",
                    "paused": "#f59e0b",
                }
                cc = QColor(palette.get(cursor.get("state", "moving"), "#38bdf8"))
                tri = QPolygonF([c, QPointF(c.x() + 18, c.y() + 8), QPointF(c.x() + 7, c.y() + 19)])
                painter.setPen(QPen(QColor("#020617"), 1.5))
                painter.setBrush(QBrush(cc))
                painter.drawPolygon(tri)
                if cursor.get("label"):
                    badge = QRectF(c.x() + 16, c.y() + 18, 66, 20)
                    painter.setBrush(QColor(15, 23, 42, 220))
                    painter.setPen(Qt.NoPen)
                    painter.drawRoundedRect(badge, 6, 6)
                    painter.setPen(cc)
                    painter.setFont(QFont("Segoe UI", 8, QFont.Bold))
                    painter.drawText(badge, Qt.AlignCenter, cursor["label"])

            painter.end()

    return AnnotationOverlayWindow(state)
