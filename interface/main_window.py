"""Embedded VICTOR desktop HUD with compact floating and expanded modes."""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QUrl, Qt, QRect, QPoint, Signal, QTimer
from PySide6.QtGui import QAction, QColor, QConicalGradient, QPainter, QPen, QRadialGradient, QRegion
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePermission, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
    QStyle,
)

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.gemini_live import VictorLiveAgent
from core.provider_bridge import TextProviderBridge
from interface.web_bridge import VictorWebBridge


class VictorWebView(QWebEngineView):
    """Transparent WebView; the top-level owner handles drag events."""


class VictorOrb(QWidget):
    """Floating/expanded WebGL orb with an explicit Qt-to-web bridge."""

    status_signal = Signal(str)
    subtitle_signal = Signal(str)
    window_mode_signal = Signal(str)

    def __init__(self, provider: str = "gemini") -> None:
        super().__init__()
        self.provider = provider.lower().strip()
        self.agent = None
        self.agent_thread: threading.Thread | None = None
        self.current_state = "idle"
        self.subtitle = "VICTOR initializing…"
        self.window_mode = "maximized"
        self._last_telemetry_time = 0.0
        self._system_telemetry_cache: dict[str, object] = {
            "cpu_percent": 0.0,
            "ram_percent": 0.0,
            "ram_used": "0.0 GB",
            "ram_total": "0.0 GB",
            "disk_percent": 0.0,
            "disk_free": "0.0 GB free",
            "uptime": "0h 0m",
            "battery": "AC POWER",
            "load_avg": "0.00 0.00 0.00",
            "mcp_active": 3,
            "mcp_total": 5,
            "mcp_tools": 40,
            "rev_active": 4,
            "kali_tools": 8,
        }
        self._web_ready = False
        self._stopping = False
        self._compact_geometry = None
        self._drag_offset = QPoint(0, 0)
        self._dragging = False
        self._drag_widgets: list[QWidget] = []
        self.phase = 0.0
        self.pulse_radius = 0.0
        self.color_idle = QColor(0, 240, 255)
        self.color_listening = QColor(48, 209, 88)
        self.color_thinking = QColor(191, 90, 242)
        self.color_speaking = QColor(10, 132, 255)
        self.current_color = self.color_idle
        self.target_color = self.color_idle
        self._state_timer = QTimer(self)
        self._state_timer.setInterval(100)
        self._state_timer.timeout.connect(self._run_web_state)
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(16)
        self.anim_timer.timeout.connect(self._animate)

        self._setup_window()
        self._setup_ui()
        self._setup_system_tray()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown)
        self._state_timer.start()
        self.anim_timer.start()
        self.status_signal.connect(self._on_status_change)
        self.subtitle_signal.connect(self._on_subtitle_change)
        self.window_mode_signal.connect(self._set_window_mode)
        self._start_agent()

    def _setup_window(self) -> None:
        self.setWindowTitle("VICTOR AI")
        self.setObjectName("victor")
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.resize(360, 360)
        self.setStyleSheet("#victor { background: transparent; border: none; }")

        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "interface", "web", "assets", "victor_icon.png")
        if os.path.exists(icon_path):
            from PySide6.QtGui import QIcon
            self.setWindowIcon(QIcon(icon_path))

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.web_view = VictorWebView(self)
        self.web_view.setContextMenuPolicy(Qt.NoContextMenu)
        self.web_view.setMouseTracking(True)
        # QWebEngineView can route page input through an internal child widget.
        # Install the filter on the view and every current child; it is repeated
        # after page load because Chromium may create its render child lazily.
        self._install_drag_filters()
        self.web_view.setAttribute(Qt.WA_TranslucentBackground, True)
        self.web_view.setStyleSheet("background: transparent; border: none;")
        settings = self.web_view.settings()
        settings.setAttribute(QWebEngineSettings.WebGLEnabled, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.ShowScrollBars, False)
        # Zero browsing restriction inside the HUD: popups, fullscreen video,
        # autoplay, plugins, PDFs, screen capture and mixed content all stay on.
        for attribute_name, enabled in (
            ("FullScreenSupportEnabled", True),
            ("JavascriptCanOpenWindows", True),
            ("PlaybackRequiresUserGesture", False),
            ("PdfViewerEnabled", True),
            ("PluginsEnabled", True),
            ("AllowRunningInsecureContent", True),
            ("ScreenCaptureEnabled", True),
            ("FocusOnNavigationEnabled", False),
        ):
            attribute = getattr(QWebEngineSettings, attribute_name, None)
            if attribute is None:  # attribute absent on this Qt version
                continue
            settings.setAttribute(attribute, enabled)
        self.web_view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.web_view.page().permissionRequested.connect(self._on_permission_requested)

        self.web_channel = QWebChannel(self.web_view.page())
        self.bridge = VictorWebBridge(
            state_provider=self._web_state,
            on_ready=self._on_web_ready,
            on_send_text=self._send_text,
            on_toggle_mute=self._toggle_mute,
            on_interrupt=self._interrupt,
            on_hide=self.hide_to_background,
            on_window_mode=self._set_window_mode,
            on_voice_profile=self._set_voice_profile,
            on_quit=self._quit,
            on_calibrate_mic=self._calibrate_microphone,
            on_wake_up=self._on_wake_up,
            on_hibernate=self._on_hibernate,
            on_sleep_for=self._on_sleep_for,
            on_set_spoken_language=self._on_set_spoken_language,
            on_approve_action=self._on_approve_action,
            on_reject_action=self._on_reject_action,
        )
        self.web_channel.registerObject("victorBridge", self.bridge)
        self.web_view.page().setWebChannel(self.web_channel)
        self.web_view.loadStarted.connect(self._on_page_load_started)
        self.web_view.loadFinished.connect(self._on_page_loaded)

        index_path = Path(__file__).parent / "web" / "dist" / "index.html"
        if not index_path.is_file():
            index_path = Path(__file__).parent / "web" / "index.html"
        self.web_view.setUrl(QUrl.fromLocalFile(str(index_path.resolve())))
        layout.addWidget(self.web_view)

        self.subtitle_label = QLabel("Initializing VICTOR…", self)
        self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setStyleSheet(
            "QLabel { color: #b2ebf2; font-family: 'Consolas', 'Segoe UI', monospace; "
            "font-size: 11px; font-weight: 600; letter-spacing: 0.5px; background: rgba(0, 18, 23, 0.88); "
            "border: none; border-radius: 12px; padding: 6px 12px; }"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(24)
        shadow.setColor(QColor(0, 196, 212, 90))
        shadow.setOffset(0, 3)
        self.subtitle_label.setGraphicsEffect(shadow)
        self.subtitle_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.subtitle_label.setGeometry(16, self.height() - 58, self.width() - 32, 50)

    def _on_permission_requested(self, permission: QWebEnginePermission) -> None:
        # No restrictions inside the HUD webview: grant every capability the
        # page asks for (media capture, geolocation, notifications, clipboard).
        permission.grant()

    def _web_state(self) -> dict[str, object]:
        host_agent = getattr(self.agent, "host_agent", self.agent)
        speech_input = getattr(self.agent, "speech_input", None)

        def number(value: object) -> float:
            try:
                result = float(value or 0.0)
            except (TypeError, ValueError):
                return 0.0
            return result if math.isfinite(result) else 0.0

        now = time.monotonic()
        if now - self._last_telemetry_time > 1.0:
            self._last_telemetry_time = now
            try:
                import psutil
                cpu_p = psutil.cpu_percent(interval=None)
                vm = psutil.virtual_memory()
                du = psutil.disk_usage("/")
                boot = psutil.boot_time()
                up_s = int(time.time() - boot)
                up_h, up_m = divmod(up_s // 60, 60)
                batt = psutil.sensors_battery()
                batt_str = f"{int(batt.percent)}%" if batt else "AC POWER"
                loads = os.getloadavg() if hasattr(os, "getloadavg") else (0.0, 0.0, 0.0)

                mcp_hub = getattr(self.agent, "mcp_hub", None)
                mcp_active = 3
                mcp_total = 5
                mcp_tools = 40
                if mcp_hub and hasattr(mcp_hub, "get_summary"):
                    summ = mcp_hub.get_summary()
                    mcp_active = summ.get("active_servers", 3)
                    mcp_total = summ.get("total_servers", 5)
                    mcp_tools = summ.get("callable_tools_count", 40)

                rev_active = 4
                rev_engine = getattr(self.agent, "revenue_engine", None)
                if rev_engine and hasattr(rev_engine, "get_summary"):
                    rev_active = rev_engine.get_summary().get("active_pipelines", 4)

                self._system_telemetry_cache.update({
                    "cpu_percent": float(cpu_p),
                    "ram_percent": float(vm.percent),
                    "ram_used": f"{vm.used / (1024**3):.1f} GB",
                    "ram_total": f"{vm.total / (1024**3):.1f} GB",
                    "disk_percent": float(du.percent),
                    "disk_free": f"{du.free / (1024**3):.1f} GB free",
                    "uptime": f"{up_h}h {up_m}m",
                    "battery": batt_str,
                    "load_avg": f"{loads[0]:.2f} {loads[1]:.2f} {loads[2]:.2f}",
                    "mcp_active": mcp_active,
                    "mcp_total": mcp_total,
                    "mcp_tools": mcp_tools,
                    "rev_active": rev_active,
                    "kali_tools": 8,
                })
            except Exception:
                pass

        active_character = getattr(host_agent, "active_character", "optimus_prime")
        voice_name = getattr(host_agent, "voice_name", "Charon")
        is_running = getattr(self.agent, "is_running", False)
        agent_conn = getattr(self.agent, "connection_state", None)
        if not agent_conn:
            connection_state = "online" if is_running else "booting"
        else:
            connection_state = agent_conn
        input_level = getattr(speech_input, "input_level", getattr(host_agent, "input_level", 0.0))
        input_threshold = getattr(
            speech_input,
            "effective_threshold",
            getattr(host_agent, "mic_voice_threshold", 0.0),
        )
        recognition_state = getattr(speech_input, "recognition_state", "")
        res = {
            "provider": self.provider,
            "status": self.current_state,
            "subtitle": self.subtitle,
            "muted": bool(getattr(self.agent, "is_muted", False)),
            "hibernating": bool(getattr(host_agent, "is_hibernating", False)),
            "wake_phrase": str(getattr(host_agent, "wake_phrase", "victor wake up")),
            "link": str(connection_state).upper() if self.agent and not self._stopping else "BOOTING",
            "window_mode": self.window_mode,
            "active_character": active_character,
            "voice": voice_name,
            "spoken_language": getattr(host_agent, "spoken_language", "en"),
            "audio_level": number(input_level),
            "input_level": number(input_level),
            "input_threshold": number(input_threshold),
            "recognition_state": str(recognition_state or ("listening" if self.current_state == "listening" else "off")),
            "output_level": number(
                getattr(host_agent, "output_level", 0.0)
                or getattr(getattr(self.agent, "voice_output", None), "output_level", 0.0)
            ),
        }
        res.update(self._system_telemetry_cache)
        return res

    def _run_web_state(self) -> None:
        if not self._web_ready or self._stopping:
            return
        payload = json.dumps(self._web_state(), ensure_ascii=False)
        try:
            self.web_view.page().runJavaScript(f"window.setVictorState({payload});")
        except Exception:
            # A page can be torn down between the timer check and this call.
            self._web_ready = False

    def _on_page_load_started(self) -> None:
        self._web_ready = False

    def _on_page_loaded(self, success: bool) -> None:
        if self._stopping:
            return
        if not success:
            self._web_ready = False
            self.subtitle_signal.emit("VICTOR HUD failed to load.")
            return
        self._install_drag_filters()
        self._web_ready = True
        self._run_web_state()

    def _install_drag_filters(self) -> None:
        for widget in [self.web_view, *self.web_view.findChildren(QWidget)]:
            if widget in self._drag_widgets:
                continue
            widget.setMouseTracking(True)
            widget.installEventFilter(self)
            self._drag_widgets.append(widget)

    def _on_web_ready(self) -> None:
        if self._stopping:
            return
        self._web_ready = True
        self._run_web_state()

    def _start_agent(self) -> None:
        def on_status(status: str) -> None:
            self.status_signal.emit(status)

        def on_subtitle(text: str) -> None:
            self.subtitle_signal.emit(text)

        def on_window_mode(mode: str) -> None:
            self.window_mode_signal.emit(mode)

        if self.provider == "gemini":
            self.agent = VictorLiveAgent(
                on_status_change=on_status,
                on_subtitle_change=on_subtitle,
                on_window_mode_change=on_window_mode,
                on_failover=self._handle_failover,
            )
        else:
            self.agent = TextProviderBridge(
                self.provider,
                on_status_change=on_status,
                on_subtitle_change=on_subtitle,
                on_window_mode_change=on_window_mode,
            )

        def run_agent() -> None:
            try:
                if self.provider == "gemini":
                    asyncio.run(self.agent.run())
                else:
                    self.agent.start()
            except Exception as exc:
                print(f"[Victor Orb] Agent thread error: {exc}")
                if self.provider == "gemini":
                    fallback = "openai" if os.getenv("OPENAI_API_KEY") else ""
                    if fallback:
                        print(f"[Victor Orb] Auto-recovering via {fallback}...")
                        self._handle_failover(fallback)
                    else:
                        self.status_signal.emit("offline")
                        self.subtitle_signal.emit(f"Gemini API link error: {exc}")
                else:
                    self.status_signal.emit("offline")
                    self.subtitle_signal.emit(f"VICTOR link error: {exc}")

        self.agent_thread = threading.Thread(target=run_agent, name="victor-agent", daemon=True)
        self.agent_thread.start()

    def _handle_failover(self, target_provider: str) -> None:
        """Seamlessly hot-swaps to offline/local provider without restarting the GUI."""
        print(f"[Victor Orb] Seamless failover initiated: target={target_provider}")
        self.provider = target_provider.lower().strip()
        self.status_signal.emit("thinking")
        self.subtitle_signal.emit(f"Swapping to {self.provider.title()} provider...")
        self.agent = TextProviderBridge(
            self.provider,
            on_status_change=self.status_signal.emit,
            on_subtitle_change=self.subtitle_signal.emit,
            on_window_mode_change=self.window_mode_signal.emit,
        )
        self.agent_thread = threading.Thread(target=self.agent.start, name="victor-failover-agent", daemon=True)
        self.agent_thread.start()

    def _on_status_change(self, status: str) -> None:
        self.current_state = status if status in {"idle", "listening", "thinking", "speaking", "offline"} else "idle"
        self.target_color = {
            "listening": self.color_listening,
            "thinking": self.color_thinking,
            "speaking": self.color_speaking,
            "offline": QColor(255, 69, 58),
        }.get(self.current_state, self.color_idle)
        self._run_web_state()

    def _push_chat_event(self, role: str, text: str) -> None:
        if not self._web_ready or self._stopping:
            return
        cleaned = str(text or "").strip()
        if not cleaned:
            return
        payload = json.dumps({
            "role": role,
            "text": cleaned,
            "provider": self.provider,
            "status": self.current_state,
            "timestamp": time.strftime("%H:%M"),
        }, ensure_ascii=False)
        try:
            self.web_view.page().runJavaScript(f"window.victorChatEvent && window.victorChatEvent({payload});")
        except Exception:
            pass

    def _on_subtitle_change(self, text: str) -> None:
        full_text = str(text or "").strip()[:8000]
        self.subtitle = full_text
        display_text = full_text
        if len(display_text) > 120:
            display_text = display_text[:117] + "..."
        self.subtitle_label.setText(display_text or "Ready when you are.")
        self._push_chat_event("assistant", full_text)
        self._run_web_state()

    def _animate(self) -> None:
        if self._stopping:
            return
        self.phase += 0.05
        self.current_color = QColor(
            int(self.current_color.red() + (self.target_color.red() - self.current_color.red()) * 0.08),
            int(self.current_color.green() + (self.target_color.green() - self.current_color.green()) * 0.08),
            int(self.current_color.blue() + (self.target_color.blue() - self.current_color.blue()) * 0.08),
        )
        if self.current_state == "listening":
            self.pulse_radius = math.sin(self.phase * 3.5) * 10.0
        elif self.current_state == "thinking":
            self.pulse_radius = math.sin(self.phase * 4.5) * 7.0
        elif self.current_state == "speaking":
            self.pulse_radius = math.sin(self.phase * 5.5) * 14.0 + random.uniform(-2.5, 2.5)
        else:
            self.pulse_radius = math.sin(self.phase) * 4.0
        self.update()

    def paintEvent(self, event) -> None:
        return super().paintEvent(event)

    def _send_text(self, text: str) -> None:
        self._push_chat_event("user", text)
        if self.agent and hasattr(self.agent, "send_text"):
            self.agent.send_text(text)

    def _toggle_mute(self) -> None:
        if not self.agent or not hasattr(self.agent, "is_muted"):
            self.subtitle_signal.emit(f"{self.provider.title()} text mode has no microphone.")
            return
        self.agent.is_muted = not self.agent.is_muted
        self.subtitle_signal.emit("🎤 Mic muted." if self.agent.is_muted else "🎤 Mic active — speak freely.")
        self._run_web_state()

    def _calibrate_microphone(self) -> None:
        calibrate = getattr(self.agent, "calibrate_microphone", None)
        if not callable(calibrate):
            speech_input = getattr(self.agent, "speech_input", None)
            calibrate = getattr(speech_input, "calibrate_microphone", None)
        if not callable(calibrate):
            self.subtitle_signal.emit(f"Microphone calibration is unavailable in {self.provider.title()} mode.")
            return
        try:
            available = calibrate()
        except Exception as exc:
            self.subtitle_signal.emit(f"Microphone calibration unavailable: {exc}")
            return
        self.subtitle_signal.emit(
            "Microphone calibration started — stay quiet briefly."
            if available
            else "Microphone calibration unavailable while muted or speaking."
        )

    def _set_voice_profile(self, profile: str) -> None:
        labels = {
            "optimus_prime": "Optimus Prime",
            "megatron": "Megatron",
            "ultron": "Ultron",
            "jarvis": "JARVIS",
        }
        if profile not in labels:
            self.subtitle_signal.emit("Unknown voice profile.")
            return
        target = self.agent.host_agent if hasattr(self.agent, "host_agent") else self.agent
        if target and hasattr(target, "request_character_persona"):
            target.request_character_persona(profile)
            self.subtitle_signal.emit(f"Switching voice to {labels[profile]}…")
        else:
            self.subtitle_signal.emit(f"Voice switching is unavailable in {self.provider.title()} mode.")

    def _interrupt(self) -> None:
        if not self.agent:
            return
        if getattr(self.agent, "is_speaking", False):
            if hasattr(self.agent, "interrupt_output"):
                self.agent.interrupt_output()
            else:
                self.agent.is_speaking = False
                output_queue = getattr(self.agent, "audio_out_queue", None)
                if output_queue:
                    while not output_queue.empty():
                        try:
                            output_queue.get_nowait()
                            output_queue.task_done()
                        except Exception:
                            break
            self.subtitle_signal.emit("VICTOR: Output interrupted.")
            self.status_signal.emit("idle")
        else:
            self.subtitle_signal.emit("VICTOR: No active output.")

    # -- hibernation / manual wake ----------------------------------------------

    def _on_wake_up(self, reason: str) -> None:
        self.subtitle = "VICTOR wake word heard — standing by, Sir."
        self.subtitle_signal.emit(self.subtitle)
        if self.agent and hasattr(self.agent, "wake_up"):
            self.agent.wake_up(reason=reason)

    def _on_hibernate(self) -> None:
        self.subtitle = "Hibernating, Sir…"
        self.subtitle_signal.emit(self.subtitle)
        if self.agent and hasattr(self.agent, "hibernate"):
            self.agent.hibernate()

    def _on_sleep_for(self, seconds: int) -> None:
        self.subtitle = f"Hibernating for {seconds}s — auto-wake online."
        self.subtitle_signal.emit(self.subtitle)
        if self.agent and hasattr(self.agent, "sleep_for"):
            self.agent.sleep_for(seconds)

    def _on_set_spoken_language(self, language: str) -> None:
        if self.agent and hasattr(self.agent, "set_spoken_language"):
            self.agent.set_spoken_language(language)

    def _set_window_mode(self, mode: str) -> None:
        if self._stopping:
            return
        normalized = (mode or "compact").strip().lower()
        if normalized in {"hidden", "hide", "tray", "minimized", "minimize", "minimized_to_tray"}:
            self.window_mode = "hidden"
            if self.isFullScreen():
                self.showNormal()
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.clearMask()
            self.hide()
            self._run_web_state()
            return

        if normalized in {"windowed", "expanded"}:
            if self.window_mode == "compact":
                self._compact_geometry = self.geometry()
            self.window_mode = "windowed"
            if self.isFullScreen():
                self.showNormal()
            self.hide()
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.clearMask()
            self.subtitle_label.hide()
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            avail = QApplication.primaryScreen().availableGeometry()
            w = min(1240, max(860, avail.width() - 80))
            h = min(760, max(580, avail.height() - 80))
            x = avail.x() + (avail.width() - w) // 2
            y = avail.y() + (avail.height() - h) // 2
            self.setGeometry(x, y, w, h)
            self.web_view.show()
            self.showNormal()
            self.show()
            self.raise_()
            self.activateWindow()
        elif normalized in {"maximized", "max", "full", "fullscreen"}:
            if self.window_mode == "compact":
                self._compact_geometry = self.geometry()
            self.window_mode = "maximized"
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.clearMask()
            self.subtitle_label.hide()
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            screen = QApplication.primaryScreen().geometry()
            self.setGeometry(screen)
            self.web_view.show()
            self.showFullScreen()
            self.raise_()
            self.activateWindow()
        else:
            was_fullscreen = self.isFullScreen() or self.window_mode == "maximized"
            self.window_mode = "compact"
            if was_fullscreen:
                self.showNormal()
            self.hide()
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            if self._compact_geometry is None:
                screen = QApplication.primaryScreen().availableGeometry()
                width = min(360, max(280, screen.width() - 32))
                height = width
                self._compact_geometry = QRect(
                    screen.right() - width - 24,
                    screen.bottom() - height - 48,
                    width,
                    height,
                )
            g = self._compact_geometry
            self.setFixedSize(g.width(), g.height())
            self.move(g.x(), g.y())
            self.setGeometry(g)
            self._apply_compact_shape()
            self.web_view.show()
            self.subtitle_label.show()
            self.subtitle_label.setGeometry(16, self.height() - 58, self.width() - 32, 50)
            self.showNormal()
            self.show()
            self.raise_()
            self.activateWindow()
            QTimer.singleShot(80, lambda: self.window_mode == "compact" and (self.setMinimumSize(220, 220), self.setMaximumSize(16777215, 16777215), self._apply_compact_shape()))
        self._run_web_state()

    def mousePressEvent(self, event) -> None:
        if self.window_mode == "compact" and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._dragging = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.window_mode == "compact" and self._drag_offset and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            self._dragging = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self.window_mode == "compact" and event.button() == Qt.MouseButton.LeftButton:
            if not self._dragging:
                self._on_orb_clicked()
            self._drag_offset = QPoint(0, 0)
            self._dragging = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._set_window_mode("compact" if self.window_mode == "maximized" else "maximized")
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _on_orb_clicked(self) -> None:
        if not self.agent:
            return
        if getattr(self.agent, "is_speaking", False):
            self._interrupt()
        else:
            self._toggle_mute()

    def _prompt_text_command(self) -> None:
        text, ok = QInputDialog.getText(
            self,
            "VICTOR Command",
            "Enter message or command for VICTOR:",
            QLineEdit.EchoMode.Normal,
            "",
        )
        if ok and text.strip():
            self._send_text(text.strip())

    def contextMenuEvent(self, event) -> None:
        if self.window_mode != "compact":
            return super().contextMenuEvent(event)
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #0b0e14; color: #00f0ff; border: 1px solid #00f0ff; }"
            "QMenu::item { padding: 6px 24px; }"
            "QMenu::item:selected { background: #00f0ff; color: #000; }"
        )
        command = QAction("Send Command…", self)
        command.triggered.connect(self._prompt_text_command)
        menu.addAction(command)
        menu.addSeparator()
        mute = QAction("Unmute Mic" if getattr(self.agent, "is_muted", False) else "Mute Mic", self)
        mute.triggered.connect(self._toggle_mute)
        menu.addAction(mute)
        hide = QAction("Hide to Tray", self)
        hide.triggered.connect(self.hide_to_background)
        menu.addAction(hide)
        menu.addSeparator()
        quit_action = QAction("Shutdown VICTOR", self)
        quit_action.triggered.connect(self._quit)
        menu.addAction(quit_action)
        menu.exec(event.globalPos())

    def eventFilter(self, watched, event) -> bool:
        """Handle global window keys, then move only the compact circular window."""
        if event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key_Escape:
                self.hide_to_background()
                event.accept()
                return True
            if event.key() == Qt.Key_F11:
                self._set_window_mode("compact" if self.window_mode == "maximized" else "maximized")
                event.accept()
                return True
        if not any(watched is widget for widget in self._drag_widgets) or self.window_mode != "compact":
            return super().eventFilter(watched, event)

        # The compact preview has one small OPEN control at bottom center.
        # Let that DOM control receive its click instead of treating it as a native drag gesture.
        if event.type() in {
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
        }:
            try:
                point = self.web_view.mapFromGlobal(event.globalPosition().toPoint())
                if (point.y() >= self.web_view.height() - 95 and abs(point.x() - self.web_view.width() // 2) <= 80) or (point.x() >= self.web_view.width() - 140 and point.y() <= 84):
                    return super().eventFilter(watched, event)
            except Exception:
                pass

        event_type = event.type()
        if event_type == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._dragging = True
            event.accept()
            return True
        if event_type == QEvent.Type.MouseMove and self._dragging:
            if event.buttons() & Qt.MouseButton.LeftButton:
                self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return True
        if event_type == QEvent.Type.MouseButtonRelease and self._dragging:
            self._dragging = False
            event.accept()
            return True
        if event_type == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._set_window_mode("compact" if self.window_mode == "maximized" else "maximized")
            event.accept()
            return True
        return super().eventFilter(watched, event)

    def _apply_compact_shape(self) -> None:
        """Apply a smooth circular boundary in compact mode so Victor is a perfect, non-bounded floating orb without any square box."""
        if self.window_mode == "compact":
            size = min(self.width(), self.height())
            x = (self.width() - size) // 2
            y = (self.height() - size) // 2
            self.setMask(QRegion(x, y, size, size, QRegion.RegionType.Ellipse))
        else:
            self.clearMask()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_compact_shape()
        if hasattr(self, "subtitle_label") and self.window_mode == "compact":
            self.subtitle_label.setGeometry(16, self.height() - 58, self.width() - 32, 50)

    def _setup_system_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self)
        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "interface", "web", "assets", "victor_icon.png")
        if os.path.exists(icon_path):
            from PySide6.QtGui import QIcon
            self.tray_icon.setIcon(QIcon(icon_path))
        else:
            self.tray_icon.setIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        tray_menu = QMenu()
        show_action = QAction("Show VICTOR", self)
        show_action.triggered.connect(self.show_from_background)
        tray_menu.addAction(show_action)
        cockpit_action = QAction("Open Tactical Cockpit HUD (F11)", self)
        cockpit_action.triggered.connect(lambda: self._set_window_mode("maximized"))
        tray_menu.addAction(cockpit_action)
        compact_action = QAction("Compact Neural Energy Orb", self)
        compact_action.triggered.connect(lambda: self._set_window_mode("compact"))
        tray_menu.addAction(compact_action)
        hide_action = QAction("Hide to Tray", self)
        hide_action.triggered.connect(self.hide_to_background)
        tray_menu.addAction(hide_action)
        tray_menu.addSeparator()
        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._quit)
        tray_menu.addAction(quit_action)
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

    def hide_to_background(self) -> None:
        self.window_mode = "hidden"
        self.hide()
        self._run_web_state()

    def show_from_background(self) -> None:
        self._set_window_mode("compact")
        self.show()
        self.activateWindow()
        self.raise_()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F11:
            self._set_window_mode("compact" if self.window_mode == "maximized" else "maximized")
            return
        if event.key() == Qt.Key_Escape:
            if self.window_mode == "maximized":
                self._set_window_mode("compact")
                return
            self.hide_to_background()
            return
        super().keyPressEvent(event)

    def _shutdown(self) -> None:
        if self._stopping:
            return
        self._stopping = True
        self._web_ready = False
        self._state_timer.stop()
        self.anim_timer.stop()
        if self.agent:
            try:
                self.agent.stop()
            except Exception as exc:
                print(f"[Victor Orb] Agent shutdown error: {exc}")

    def _quit(self) -> None:
        self._shutdown()
        self.tray_icon.hide()
        QApplication.quit()

    def _on_approve_action(self, request_id: str, persistent: bool = False) -> None:
        try:
            from core.permissions import ApprovalAction, PermissionManager
            pm = (
                getattr(self.agent, "permissions", None)
                or getattr(self.agent, "permission_manager", None)
                or PermissionManager()
            )
            action = ApprovalAction.ALWAYS_ALLOW if persistent else ApprovalAction.ALLOW_ONCE
            pm.resolve_approval(request_id, action, reason="Approved via Web HUD")
        except Exception as e:
            print(f"[Victor Orb] Error resolving approval {request_id}: {e}")

    def _on_reject_action(self, request_id: str, reason: str = "") -> None:
        try:
            from core.permissions import ApprovalAction, PermissionManager
            pm = (
                getattr(self.agent, "permissions", None)
                or getattr(self.agent, "permission_manager", None)
                or PermissionManager()
            )
            pm.resolve_approval(request_id, ApprovalAction.REJECT, reason=reason or "Rejected via Web HUD")
        except Exception as e:
            print(f"[Victor Orb] Error rejecting approval {request_id}: {e}")

    def closeEvent(self, event) -> None:
        self._quit()
        event.accept()


def main(provider: str = "gemini", initial_mode: str = "maximized") -> None:
    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("victor")
    app.setApplicationDisplayName("VICTOR AI")
    app.setDesktopFileName("victor.desktop")

    icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "interface", "web", "assets", "victor_icon.png")
    if os.path.exists(icon_path):
        from PySide6.QtGui import QIcon
        app.setWindowIcon(QIcon(icon_path))

    pipe_name = "victor_summon_pipe"

    # Try connecting to an existing running instance
    socket = QLocalSocket()
    socket.connectToServer(pipe_name)
    if socket.waitForConnected(250):
        socket.write(b"summon\n")
        socket.waitForBytesWritten(250)
        socket.disconnectFromServer()
        print("[Victor] Summoned existing running instance.")
        return

    # No existing instance: start the local IPC server
    server = QLocalServer()
    QLocalServer.removeServer(pipe_name)
    server.listen(pipe_name)

    window = VictorOrb(provider=provider)
    window._set_window_mode(initial_mode)
    window.show()
    window.raise_()
    window.activateWindow()

    def handle_new_connection() -> None:
        client = server.nextPendingConnection()
        if client:
            client.waitForReadyRead(150)
            data = bytes(client.readAll()).decode("utf-8", errors="ignore").strip()
            if "summon" in data or not data:
                window.show_from_background()
            client.disconnectFromServer()

    server.newConnection.connect(handle_new_connection)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
