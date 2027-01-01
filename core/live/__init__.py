"""Real-time full-duplex streaming engine components for VICTOR (VICTOR Live P1).

Provides modular, testable building blocks with graceful degradation when
optional native acceleration libraries (numpy, cv2, mss, dxcam, webrtcvad,
silero-vad, webrtc-audio-processing) are unavailable.
"""

from .audio_pipeline import (
    EchoCanceller,
    LocalWakeWordMonitor,
    StatefulAudioDSP,
    VADResult,
    VoiceActivityDetector,
)
from .session_engine import (
    DEFAULT_LIVE_SILENCE_MS,
    build_realtime_input_config,
    drain_asyncio_queue,
    ws_keepalive_settings,
)
from .tool_dispatcher import (
    AsyncToolDispatcher,
    ToolExecutionRecord,
    ToolRouter,
)
from .video_pipeline import (
    AdaptiveScreenStreamer,
    BlackoutZonePolicy,
    ScreenFrame,
)

__all__ = [
    "AdaptiveScreenStreamer",
    "AsyncToolDispatcher",
    "BlackoutZonePolicy",
    "DEFAULT_LIVE_SILENCE_MS",
    "EchoCanceller",
    "LocalWakeWordMonitor",
    "ScreenFrame",
    "StatefulAudioDSP",
    "ToolExecutionRecord",
    "ToolRouter",
    "VADResult",
    "VoiceActivityDetector",
    "build_realtime_input_config",
    "drain_asyncio_queue",
    "ws_keepalive_settings",
]
