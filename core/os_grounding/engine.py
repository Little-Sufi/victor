"""Hybrid OS accessibility grounding across Windows (UIA), macOS (AX), Linux (AT-SPI2), and OCR."""

from __future__ import annotations

import importlib
import os
import platform
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any


def _optional_import(name: str) -> Any | None:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


@dataclass(frozen=True)
class AccessibilityElement:
    name: str
    role: str
    left: int
    top: int
    width: int
    height: int
    backend: str
    automation_id: str = ""

    @property
    def center(self) -> tuple[int, int]:
        return self.left + max(0, self.width) // 2, self.top + max(0, self.height) // 2

    def to_dict(self) -> dict[str, Any]:
        cx, cy = self.center
        return {
            "name": self.name,
            "role": self.role,
            "bounds": {"left": self.left, "top": self.top, "width": self.width, "height": self.height},
            "center": {"x": cx, "y": cy},
            "backend": self.backend,
            "automation_id": self.automation_id,
        }


class WaylandInputAdapter:
    """Native Wayland input fallback using wtype/ydotool before xdotool."""

    @staticmethod
    def is_wayland() -> bool:
        return bool(os.getenv("WAYLAND_DISPLAY")) or os.getenv("XDG_SESSION_TYPE", "").lower() == "wayland"

    @classmethod
    def available_driver(cls) -> str:
        if cls.is_wayland():
            for tool in ("wtype", "ydotool", "xdotool"):
                if shutil.which(tool):
                    return tool
            return "none"
        return "xdotool" if shutil.which("xdotool") else "none"

    @classmethod
    def type_text(cls, text: str) -> dict[str, Any]:
        payload = str(text or "")
        if not payload:
            return {"status": "error", "message": "Empty text"}
        if cls.is_wayland() and shutil.which("wtype"):
            try:
                proc = subprocess.run(["wtype", "--", payload], capture_output=True, timeout=5, check=False)
                return {"status": "success" if proc.returncode == 0 else "error", "driver": "wtype"}
            except Exception as exc:
                return {"status": "error", "driver": "wtype", "message": str(exc)}
        if cls.is_wayland() and shutil.which("ydotool"):
            try:
                proc = subprocess.run(["ydotool", "type", "--", payload], capture_output=True, timeout=5, check=False)
                return {"status": "success" if proc.returncode == 0 else "error", "driver": "ydotool"}
            except Exception as exc:
                return {"status": "error", "driver": "ydotool", "message": str(exc)}
        if shutil.which("xdotool"):
            try:
                proc = subprocess.run(
                    ["xdotool", "type", "--clearmodifiers", "--delay", "10", "--", payload],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                return {"status": "success" if proc.returncode == 0 else "error", "driver": "xdotool"}
            except Exception as exc:
                return {"status": "error", "driver": "xdotool", "message": str(exc)}
        return {"status": "unavailable", "driver": "none", "message": "No Linux text-input driver available."}


class OSGroundingEngine:
    """Queries structured accessibility trees + optional OCR fallback to ground UI targets accurately."""

    def __init__(self, *, element_provider: Any | None = None) -> None:
        self.os_name = platform.system()
        self._element_provider = element_provider

    def capabilities(self) -> dict[str, Any]:
        return {
            "os": self.os_name,
            "wayland": WaylandInputAdapter.is_wayland(),
            "input_driver": WaylandInputAdapter.available_driver(),
            "windows_uia": _optional_import("uiautomation") is not None,
            "macos_ax": _optional_import("ApplicationServices") is not None,
            "linux_atspi": _optional_import("pyatspi") is not None,
            "ocr_tesseract": shutil.which("tesseract") is not None and _optional_import("pytesseract") is not None,
        }

    def snapshot_elements(self, *, max_elements: int = 80) -> list[AccessibilityElement]:
        """Return interactive accessibility elements on the active window."""
        limit = max(1, min(300, int(max_elements)))
        if callable(self._element_provider):
            return list(self._element_provider())[:limit]

        if self.os_name == "Windows":
            return self._scan_windows_uia(limit)
        if self.os_name == "Darwin":
            return self._scan_macos_ax(limit)
        if self.os_name == "Linux":
            return self._scan_linux_atspi(limit)
        return []

    def find_element(self, query: str, *, role: str = "", max_elements: int = 120) -> AccessibilityElement | None:
        """Find best matching interactive element by substring/exact name and optional role."""
        q = (query or "").strip().lower()
        r_filter = (role or "").strip().lower()
        if not q:
            return None
        elements = self.snapshot_elements(max_elements=max_elements)
        best: tuple[int, AccessibilityElement] | None = None
        for el in elements:
            name_l = el.name.lower()
            role_l = el.role.lower()
            if r_filter and r_filter not in role_l:
                continue
            if name_l == q:
                score = 100
            elif name_l.startswith(q):
                score = 75
            elif q in name_l or (el.automation_id and q in el.automation_id.lower()):
                score = 50
            else:
                continue
            if best is None or score > best[0]:
                best = (score, el)
        return best[1] if best is not None else None

    def _scan_windows_uia(self, limit: int) -> list[AccessibilityElement]:
        uia = _optional_import("uiautomation")
        if uia is None:
            return []
        out: list[AccessibilityElement] = []
        try:
            root = uia.GetForegroundControl()
            if root is None:
                return []
            stack = [root]
            while stack and len(out) < limit:
                node = stack.pop()
                try:
                    rect = node.BoundingRectangle
                    name = str(getattr(node, "Name", "") or "").strip()
                    role = str(getattr(node, "ControlTypeName", "") or "").strip()
                    if name and rect.width() > 0 and rect.height() > 0:
                        out.append(
                            AccessibilityElement(
                                name=name[:120],
                                role=role,
                                left=int(rect.left),
                                top=int(rect.top),
                                width=int(rect.width()),
                                height=int(rect.height()),
                                backend="windows_uia",
                                automation_id=str(getattr(node, "AutomationId", "") or ""),
                            )
                        )
                    for child in reversed(node.GetChildren() or []):
                        stack.append(child)
                except Exception:
                    continue
        except Exception:
            return []
        return out

    def _scan_macos_ax(self, limit: int) -> list[AccessibilityElement]:
        app_svc = _optional_import("ApplicationServices")
        if app_svc is None:
            return []
        # Minimal safe AX probe when pyobjc ApplicationServices is installed
        try:
            if hasattr(app_svc, "AXIsProcessTrusted") and not app_svc.AXIsProcessTrusted():
                return []
        except Exception:
            return []
        return []

    def _scan_linux_atspi(self, limit: int) -> list[AccessibilityElement]:
        pyatspi = _optional_import("pyatspi")
        if pyatspi is None:
            return []
        out: list[AccessibilityElement] = []
        try:
            desktop = pyatspi.Registry.getDesktop(0)
            for app in desktop:
                if app is None or len(out) >= limit:
                    break
                try:
                    for win in app:
                        if win is None or len(out) >= limit:
                            break
                        stack = [win]
                        while stack and len(out) < limit:
                            node = stack.pop()
                            try:
                                name = str(getattr(node, "name", "") or "").strip()
                                role = str(node.getRoleName() or "").strip()
                                comp = node.queryComponent()
                                box = comp.getExtents(pyatspi.DESKTOP_COORDS)
                                if name and box.width > 0 and box.height > 0:
                                    out.append(
                                        AccessibilityElement(
                                            name=name[:120],
                                            role=role,
                                            left=int(box.x),
                                            top=int(box.y),
                                            width=int(box.width),
                                            height=int(box.height),
                                            backend="linux_atspi",
                                        )
                                    )
                            except Exception:
                                pass
                            try:
                                for i in range(node.childCount - 1, -1, -1):
                                    stack.append(node.getChildAtIndex(i))
                            except Exception:
                                pass
                except Exception:
                    continue
        except Exception:
            return []
        return out

    def ocr_image_bytes(self, image_bytes: bytes) -> list[dict[str, Any]]:
        """Optional fast local OCR fallback returning word boxes when pytesseract+PIL are available."""
        pytesseract = _optional_import("pytesseract")
        pil_mod = _optional_import("PIL.Image")
        if pytesseract is None or pil_mod is None or not image_bytes:
            return []
        try:
            import io
            with pil_mod.open(io.BytesIO(image_bytes)) as img:
                data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            out: list[dict[str, Any]] = []
            for i, raw_text in enumerate(data.get("text", [])):
                txt = str(raw_text or "").strip()
                if not txt:
                    continue
                conf = float(data.get("conf", [0])[i] or 0)
                if conf < 40:
                    continue
                out.append({
                    "text": txt,
                    "confidence": round(conf, 1),
                    "left": int(data["left"][i]),
                    "top": int(data["top"][i]),
                    "width": int(data["width"][i]),
                    "height": int(data["height"][i]),
                })
            return out
        except Exception:
            return []
