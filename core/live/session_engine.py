"""Gemini Live session helpers: VAD endpointing config, keepalive policy, and queue draining."""

from __future__ import annotations

import asyncio
import os
from typing import Any


DEFAULT_LIVE_SILENCE_MS = 380
DEFAULT_LIVE_PREFIX_MS = 120


def ws_keepalive_settings() -> dict[str, Any]:
    """Return WebSocket ping settings (defaults keepalive disabled only if explicitly unset).

    Unlike hardcoding ``ping_interval=None``, allows opt-in tuning via
    ``VICTOR_WS_PING_INTERVAL`` and ``VICTOR_WS_PING_TIMEOUT``.
    """
    raw_interval = os.getenv("VICTOR_WS_PING_INTERVAL", "").strip()
    raw_timeout = os.getenv("VICTOR_WS_PING_TIMEOUT", "").strip()
    interval: float | None = None
    timeout: float | None = None
    if raw_interval:
        try:
            val = float(raw_interval)
            interval = val if val > 0 else None
        except ValueError:
            interval = None
    if raw_timeout:
        try:
            val = float(raw_timeout)
            timeout = val if val > 0 else None
        except ValueError:
            timeout = None
    return {"ping_interval": interval, "ping_timeout": timeout}


def build_realtime_input_config(types_module: Any) -> Any | None:
    """Build low-latency server VAD config when supported by installed google-genai SDK."""
    cfg_cls = getattr(types_module, "RealtimeInputConfig", None)
    aad_cls = getattr(types_module, "AutomaticActivityDetection", None)
    if cfg_cls is None or aad_cls is None:
        return None
    try:
        silence_ms = max(200, min(1500, int(os.getenv("VICTOR_LIVE_SILENCE_MS", str(DEFAULT_LIVE_SILENCE_MS)))))
    except ValueError:
        silence_ms = DEFAULT_LIVE_SILENCE_MS
    try:
        prefix_ms = max(40, min(400, int(os.getenv("VICTOR_LIVE_PREFIX_MS", str(DEFAULT_LIVE_PREFIX_MS)))))
    except ValueError:
        prefix_ms = DEFAULT_LIVE_PREFIX_MS

    kwargs: dict[str, Any] = {
        "silence_duration_ms": silence_ms,
        "prefix_padding_ms": prefix_ms,
    }
    end_sens_enum = getattr(types_module, "EndSensitivity", None)
    if end_sens_enum is not None and hasattr(end_sens_enum, "END_SENSITIVITY_HIGH"):
        kwargs["end_of_speech_sensitivity"] = end_sens_enum.END_SENSITIVITY_HIGH
    start_sens_enum = getattr(types_module, "StartSensitivity", None)
    if start_sens_enum is not None and hasattr(start_sens_enum, "START_SENSITIVITY_HIGH"):
        kwargs["start_of_speech_sensitivity"] = start_sens_enum.START_SENSITIVITY_HIGH
    try:
        return cfg_cls(automatic_activity_detection=aad_cls(**kwargs))
    except Exception:
        return None


def drain_asyncio_queue(q: asyncio.Queue[Any] | None) -> int:
    """Drain an asyncio.Queue safely while calling task_done() for every drained item."""
    if q is None:
        return 0
    drained = 0
    while not q.empty():
        try:
            q.get_nowait()
            q.task_done()
            drained += 1
        except Exception:
            break
    return drained
