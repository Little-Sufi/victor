"""Cross-platform OS accessibility grounding (UIA / AXUIElement / AT-SPI2 / OCR) & Wayland input."""

from .engine import (
    AccessibilityElement,
    OSGroundingEngine,
    WaylandInputAdapter,
)

__all__ = [
    "AccessibilityElement",
    "OSGroundingEngine",
    "WaylandInputAdapter",
]
