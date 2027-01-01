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
from PySide6.QtWebEngineCore import QWebEngineSettings
try:
    from PySide6.QtWebEngineCore import QWebEnginePermission
except ImportError:  # PySide6 < 6.8
    QWebEnginePermission = None  # type: ignore[assignment,misc]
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
    failover_signal = Signal(str)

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
            "mcp_active": 0,
            "mcp_total": 0,
            "mcp_tools": 0,
            "rev_active": 0,
            "kali_tools": 0,
        }
        self._web_ready = False
        self._stopping = False
        self._theme = "auto"
        self._always_on_top = True
        self._failover_lock = threading.Lock()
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
        self.failover_signal.connect(self._handle_failover)

        self._setup_window()
        self._setup_ui()
        self._setup_system_tray()
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown)
        self._state_timer.start()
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
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        settings.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.ShowScrollBars, False)
        for attribute_name, enabled in (
            ("FullScreenSupportEnabled", True),
            ("JavascriptCanOpenWindows", False),
            ("PlaybackRequiresUserGesture", False),
            ("PdfViewerEnabled", True),
            ("PluginsEnabled", False),
            ("AllowRunningInsecureContent", False),
            ("ScreenCaptureEnabled", False),
            ("FocusOnNavigationEnabled", False),
        ):
            attribute = getattr(QWebEngineSettings, attribute_name, None)
            if attribute is None:  # attribute absent on this Qt version
                continue
            settings.setAttribute(attribute, enabled)
        self.web_view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        if hasattr(self.web_view.page(), "permissionRequested"):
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
            on_set_action_speed=self._on_set_action_speed,
            on_set_focus_mode=self._on_set_focus_mode,
            on_resume_control=self._on_resume_control,
            on_answer_dot_question=self._on_answer_dot_question,
            on_add_dot_goal=self._on_add_dot_goal,
            on_ack_usage_pause=self._on_ack_usage_pause,
            on_save_custom_instructions=self._on_save_custom_instructions,
            on_clear_overlay=self._on_clear_overlay,
            on_set_theme=self._on_set_theme,
            on_toggle_plugin=self._on_toggle_plugin,
            on_set_plugin_policy=self._on_set_plugin_policy,
            on_add_custom_plugin=self._on_add_custom_plugin,
            on_set_global_auto_analyze=self._on_set_global_auto_analyze,
            on_analyze_plugin_event=self._on_analyze_plugin_event,
            on_toggle_mcp_server=self._on_toggle_mcp_server,
            on_add_mcp_server=self._on_add_mcp_server,
            on_remove_mcp_server=self._on_remove_mcp_server,
            on_set_always_on_top=self._on_set_always_on_top,
            on_set_autonomy_mode=self._on_set_autonomy_mode,
            on_run_victor_briefing=self._on_run_victor_briefing,
            on_save_api_key=self._on_save_api_key,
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

    def _on_permission_requested(self, permission) -> None:
        # Restrict WebEngine permissions strictly to local HUD media/notifications.
        if QWebEnginePermission is None:
            return
        try:
            origin = permission.origin()
            is_local = origin.isLocalFile() or origin.host() in {"127.0.0.1", "localhost"}
            ptype = permission.permissionType()
            allowed_types = {
                getattr(QWebEnginePermission.PermissionType, name, None)
                for name in ("MediaAudioCapture", "MediaVideoCapture", "MediaAudioVideoCapture", "Notifications")
            }
            if is_local and ptype in allowed_types:
                permission.grant()
            else:
                permission.deny()
        except Exception:
            try:
                permission.deny()
            except Exception:
                pass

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
                mcp_active = 0
                mcp_total = 0
                mcp_tools = 0
                if mcp_hub and hasattr(mcp_hub, "get_summary"):
                    summ = mcp_hub.get_summary()
                    mcp_active = int(summ.get("active_servers", 0) or 0)
                    mcp_total = int(summ.get("total_servers", 0) or 0)
                    mcp_tools = int(summ.get("callable_tools_count", 0) or 0)

                rev_active = 0
                rev_engine = getattr(self.agent, "revenue_engine", None)
                if rev_engine and hasattr(rev_engine, "get_summary"):
                    rev_active = int(rev_engine.get_summary().get("active_pipelines", 0) or 0)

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
                    "kali_tools": 0,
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
        host_arbiter = getattr(host_agent, "input_arbiter", None)
        host_usage = getattr(host_agent, "usage_meter", None)
        host_dot = getattr(host_agent, "dot_engine", None)
        host_perms = getattr(host_agent, "permissions", None) or getattr(self.agent, "permissions", None)
        pending_cards: list[dict[str, object]] = []
        if host_perms is not None:
            try:
                if hasattr(host_perms, "get_pending_approvals"):
                    pending_cards = [
                        c.to_dict() if hasattr(c, "to_dict") else dict(c)
                        for c in host_perms.get_pending_approvals()
                    ]
                elif hasattr(host_perms, "_approval_cards"):
                    pending_cards = [
                        c.to_dict()
                        for c in host_perms._approval_cards.values()
                        if getattr(c, "status", "") == "pending"
                    ]
            except Exception:
                pending_cards = []
        res["arbiter"] = (
            host_arbiter.snapshot().to_dict()
            if host_arbiter is not None and hasattr(host_arbiter, "snapshot")
            else {"paused": False, "action_speed": "balanced", "focus_mode": "automatic", "reason": ""}
        )
        res["usage"] = (
            host_usage.snapshot()
            if host_usage is not None and hasattr(host_usage, "snapshot")
            else {"usage_pct": 0.0, "estimated_usd": 0.0, "paused": False}
        )
        res["dot"] = (
            host_dot.snapshot()
            if host_dot is not None and hasattr(host_dot, "snapshot")
            else {"active_goals": [], "pending_questions": [], "custom_instructions": ""}
        )
        res["pending_approvals"] = pending_cards
        scheme = ""
        try:
            app = QApplication.instance()
            hints = app.styleHints() if app is not None else None
            cs = hints.colorScheme() if hints is not None and hasattr(hints, "colorScheme") else None
            if cs is not None:
                name = str(getattr(cs, "name", "")).lower()
                if "light" in name:
                    scheme = "light"
                elif "dark" in name:
                    scheme = "dark"
        except Exception:
            scheme = ""
        res["theme"] = self._theme
        res["color_scheme"] = scheme
        skill_forge = getattr(host_agent, "skill_forge", None)
        if skill_forge is not None and hasattr(skill_forge, "list_skills"):
            try:
                res["skills_count"] = len(skill_forge.list_skills())
            except Exception:
                res["skills_count"] = 0
        planner = getattr(host_agent, "intelligence_planner", None)
        if planner is not None and hasattr(planner, "domain_cards"):
            try:
                res["domains"] = planner.domain_cards()
            except Exception:
                pass
        pm = getattr(host_agent, "plugin_manager", None)
        if pm is not None and hasattr(pm, "snapshot"):
            try:
                res["plugins_hub"] = pm.snapshot()
            except Exception:
                pass
        hub = getattr(host_agent, "mcp_hub", None) or getattr(self.agent, "mcp_hub", None)
        if hub is not None and hasattr(hub, "list_server_cards"):
            try:
                res["mcp_servers"] = hub.list_server_cards()
            except Exception:
                pass
        res["always_on_top"] = bool(self._always_on_top)
        try:
            from core.victor_autopilot import api_key_status
            res["api_keys"] = api_key_status()
        except Exception:
            res["api_keys"] = {"gemini": bool(os.getenv("GEMINI_API_KEY", "").strip())}
        autopilot = getattr(host_agent, "autopilot", None)
        if autopilot is not None and hasattr(autopilot, "snapshot"):
            try:
                res["autopilot"] = autopilot.snapshot()
            except Exception:
                pass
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
                on_failover=self.failover_signal.emit,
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
                        self.failover_signal.emit(fallback)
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
        with self._failover_lock:
            target = target_provider.lower().strip()
            if self._stopping or not target:
                return
            print(f"[Victor Orb] Seamless failover initiated: target={target}")
            old_agent = self.agent
            self.provider = target
            self.status_signal.emit("thinking")
            self.subtitle_signal.emit(f"Swapping to {self.provider.title()} provider...")
            if old_agent is not None:
                try:
                    old_agent.stop()
                except Exception as exc:
                    print(f"[Victor Orb] Prior agent stop during failover failed: {exc}")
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
            "butler": "VICTOR PRIME",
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

    def _base_flags(self, *, tool: bool = False):
        flags = Qt.FramelessWindowHint
        if self._always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        if tool:
            flags |= Qt.Tool
        return flags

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

        if normalized in {"orb_window", "big_orb", "orb_studio", "full_orb", "orb"}:
            self.window_mode = "orb_window"
            if self.isFullScreen():
                self.showNormal()
            self.setMinimumSize(500, 500)
            self.setMaximumSize(700, 720)
            self.clearMask()
            self.subtitle_label.hide()
            self.setWindowFlags(self._base_flags(tool=True))
            screen = QApplication.primaryScreen().availableGeometry()
            width = min(620, max(520, screen.width() - 40))
            height = min(610, max(520, screen.height() - 48))
            x = screen.x() + (screen.width() - width) // 2
            y = screen.y() + (screen.height() - height) // 2
            self.setGeometry(x, y, width, height)
            self.web_view.show()
            self.show()
            self.raise_()
            self.activateWindow()
        elif normalized in {"dropdown", "menu"}:
            self.window_mode = "dropdown"
            if self.isFullScreen():
                self.showNormal()
            self.setMinimumSize(540, 260)
            self.setMaximumSize(780, 420)
            self.clearMask()
            self.subtitle_label.hide()
            self.setWindowFlags(self._base_flags(tool=True))
            screen = QApplication.primaryScreen().availableGeometry()
            width = min(720, max(560, screen.width() - 32))
            height = min(340, max(280, screen.height() - 60))
            x = screen.x() + (screen.width() - width) // 2
            y = screen.y() + 18
            self.setGeometry(x, y, width, height)
            self.web_view.show()
            self.show()
            self.raise_()
            self.activateWindow()
        elif normalized in {"windowed", "expanded"}:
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
            self.setWindowFlags(self._base_flags(tool=False))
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
            self.setWindowFlags(self._base_flags(tool=False))
            screen = QApplication.primaryScreen().geometry()
            self.setGeometry(screen)
            self.web_view.show()
            self.showFullScreen()
            self.raise_()
            self.activateWindow()
        elif normalized in {"expanded_pill", "pill_open", "dashboard", "panel"}:
            self.window_mode = "expanded_pill"
            if self.isFullScreen():
                self.showNormal()
            self.setMinimumSize(560, 340)
            self.setMaximumSize(800, 760)
            self.clearMask()
            self.subtitle_label.hide()
            self.setWindowFlags(self._base_flags(tool=True))
            screen = QApplication.primaryScreen().availableGeometry()
            width = min(748, max(580, screen.width() - 32))
            height = min(700, max(460, screen.height() - 40))
            x = screen.x() + (screen.width() - width) // 2
            y = screen.y() + 18
            self.setGeometry(x, y, width, height)
            self.web_view.show()
            self.show()
            self.raise_()
            self.activateWindow()
        else:
            was_fullscreen = self.isFullScreen() or self.window_mode == "maximized"
            self.window_mode = "compact"
            if was_fullscreen:
                self.showNormal()
            self.setWindowFlags(self._base_flags(tool=True))
            screen = QApplication.primaryScreen().availableGeometry()
            width = min(748, max(540, screen.width() - 32))
            height = 96
            if self._compact_geometry is None:
                self._compact_geometry = QRect(
                    screen.x() + (screen.width() - width) // 2,
                    screen.y() + 18,
                    width,
                    height,
                )
            else:
                self._compact_geometry = QRect(self._compact_geometry.x(), self._compact_geometry.y(), width, height)
            g = self._compact_geometry
            self.setMinimumSize(420, 84)
            self.setMaximumSize(760, 120)
            self.setGeometry(g)
            self.clearMask()
            self.subtitle_label.hide()
            self.web_view.show()
            self.showNormal()
            self.show()
            self.raise_()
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
            if event.key() == Qt.Key_Escape and self.window_mode == "compact":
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
        """Keep the floating pill unclipped (rounded glass rendered in CSS)."""
        self.clearMask()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_compact_shape()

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
        pill_open_action = QAction("Open VICTOR Drawer", self)
        pill_open_action.triggered.connect(lambda: self._set_window_mode("expanded_pill"))
        tray_menu.addAction(pill_open_action)
        compact_action = QAction("Compact Floating Pill", self)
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
            self._set_window_mode("compact" if self.window_mode == "expanded_pill" else "expanded_pill")
            return
        if event.key() == Qt.Key_Escape:
            if self.window_mode == "expanded_pill" or self.window_mode == "maximized":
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
            from core.permissions import ApprovalAction
            pm = (
                getattr(self.agent, "permissions", None)
                or getattr(self.agent, "permission_manager", None)
            )
            if pm is None:
                print(f"[Victor Orb] No active permission manager to approve {request_id}")
                return
            action = ApprovalAction.ALWAYS_ALLOW if persistent else ApprovalAction.ALLOW_ONCE
            pm.resolve_approval(request_id, action, reason="Approved via Web HUD")
        except Exception as e:
            print(f"[Victor Orb] Error resolving approval {request_id}: {e}")

    def _on_reject_action(self, request_id: str, reason: str = "") -> None:
        try:
            from core.permissions import ApprovalAction
            pm = (
                getattr(self.agent, "permissions", None)
                or getattr(self.agent, "permission_manager", None)
            )
            if pm is None:
                print(f"[Victor Orb] No active permission manager to reject {request_id}")
                return
            pm.resolve_approval(request_id, ApprovalAction.REJECT, reason=reason or "Rejected via Web HUD")
        except Exception as e:
            print(f"[Victor Orb] Error rejecting approval {request_id}: {e}")

    def _host_agent(self):
        return getattr(self.agent, "host_agent", None) or self.agent

    def _on_set_action_speed(self, speed: str) -> None:
        arbiter = getattr(self._host_agent(), "input_arbiter", None)
        if arbiter is not None:
            arbiter.set_action_speed(speed)
        self._run_web_state()

    def _on_set_focus_mode(self, mode: str) -> None:
        arbiter = getattr(self._host_agent(), "input_arbiter", None)
        if arbiter is not None:
            arbiter.set_focus_mode(mode)
        self._run_web_state()

    def _on_resume_control(self) -> None:
        arbiter = getattr(self._host_agent(), "input_arbiter", None)
        if arbiter is not None:
            arbiter.resume()
        self._run_web_state()

    def _on_answer_dot_question(self, question_id: str, answer: str) -> None:
        dot = getattr(self._host_agent(), "dot_engine", None)
        if dot is not None:
            dot.answer_question(question_id, answer)
        self._send_text(f"Regarding your question: {answer}")
        self._run_web_state()

    def _on_add_dot_goal(self, title: str) -> None:
        dot = getattr(self._host_agent(), "dot_engine", None)
        if dot is not None:
            dot.add_goal(title)
        self._run_web_state()

    def _on_ack_usage_pause(self) -> None:
        usage = getattr(self._host_agent(), "usage_meter", None)
        if usage is not None:
            usage.acknowledge_pause()
        self._run_web_state()

    def _on_save_custom_instructions(self, text: str) -> None:
        dot = getattr(self._host_agent(), "dot_engine", None)
        if dot is not None:
            dot.set_custom_instructions(text)
        self._run_web_state()

    def _on_clear_overlay(self) -> None:
        overlay = getattr(self._host_agent(), "overlay_state", None)
        if overlay is not None:
            overlay.clear()
        self._run_web_state()

    def _on_set_theme(self, theme: str) -> None:
        cleaned = (theme or "auto").strip().lower()
        if cleaned in {"auto", "obsidian", "arc", "daylight"}:
            self._theme = cleaned
        self._run_web_state()

    def _on_toggle_plugin(self, plugin_id: str, enabled: bool) -> None:
        pm = getattr(self._host_agent(), "plugin_manager", None)
        if pm is not None:
            pm.set_plugin_enabled(plugin_id, enabled)
        self._run_web_state()

    def _on_set_plugin_policy(self, plugin_id: str, policy: str) -> None:
        pm = getattr(self._host_agent(), "plugin_manager", None)
        if pm is not None:
            pm.set_plugin_policy(plugin_id, policy)
        self._run_web_state()

    def _on_add_custom_plugin(self, payload_json: str) -> None:
        pm = getattr(self._host_agent(), "plugin_manager", None)
        if pm is not None:
            try:
                data = json.loads(payload_json or "{}")
                if isinstance(data, dict):
                    pm.add_custom_plugin(
                        name=str(data.get("name", "")),
                        category=str(data.get("category", "data_automation")),
                        description=str(data.get("description", "")),
                        endpoint_url=str(data.get("endpoint_url", "")),
                        required_env=list(data.get("required_env") or []),
                        auto_policy=str(data.get("auto_policy", "draft")),
                    )
            except Exception:
                pass
        self._run_web_state()

    def _on_set_global_auto_analyze(self, enabled: bool) -> None:
        pm = getattr(self._host_agent(), "plugin_manager", None)
        if pm is not None:
            pm.set_global_auto_analyze(enabled)
        self._run_web_state()

    def _on_analyze_plugin_event(self, plugin_id: str, event_type: str, content: str, sender: str) -> None:
        ar = getattr(self._host_agent(), "auto_responder", None)
        if ar is not None:
            ar.analyze_and_respond(plugin_id, event_type, content, sender=sender)
        self._run_web_state()

    def _on_toggle_mcp_server(self, name: str, enabled: bool) -> None:
        hub = getattr(self._host_agent(), "mcp_hub", None) or getattr(self.agent, "mcp_hub", None)
        if hub is not None and hasattr(hub, "set_server_enabled"):
            hub.set_server_enabled(name, enabled)
        self._run_web_state()

    def _on_add_mcp_server(self, payload_json: str) -> None:
        hub = getattr(self._host_agent(), "mcp_hub", None) or getattr(self.agent, "mcp_hub", None)
        if hub is not None and hasattr(hub, "save_server_config"):
            try:
                data = json.loads(payload_json or "{}")
                if isinstance(data, dict):
                    hub.save_server_config(
                        name=str(data.get("name", "")),
                        transport=str(data.get("transport", "stdio")),
                        command=str(data.get("command", "")),
                        args=list(data.get("args") or []),
                        url=str(data.get("url", "")),
                        description=str(data.get("description", "")),
                        env_keys=list(data.get("env_keys") or []),
                        enabled=bool(data.get("enabled", True)),
                    )
            except Exception:
                pass
        self._run_web_state()

    def _on_remove_mcp_server(self, name: str) -> None:
        hub = getattr(self._host_agent(), "mcp_hub", None) or getattr(self.agent, "mcp_hub", None)
        if hub is not None and hasattr(hub, "remove_server"):
            hub.remove_server(name)
        self._run_web_state()

    def _on_set_always_on_top(self, enabled: bool) -> None:
        self._always_on_top = bool(enabled)
        self._set_window_mode(self.window_mode or "compact")

    def _on_set_autonomy_mode(self, mode: str) -> None:
        autopilot = getattr(self._host_agent(), "autopilot", None)
        if autopilot is not None and hasattr(autopilot, "set_mode"):
            autopilot.set_mode(mode)
        self._run_web_state()

    def _on_run_victor_briefing(self) -> None:
        autopilot = getattr(self._host_agent(), "autopilot", None)
        if autopilot is not None and hasattr(autopilot, "run_cycle"):
            autopilot.run_cycle()
        self._run_web_state()

    def _on_save_api_key(self, key_name: str, value: str) -> None:
        from core.victor_autopilot import save_api_key_to_env

        res = save_api_key_to_env(key_name, value)
        if res.get("ok"):
            self.subtitle = f"{res['key']} saved securely to local .env."
        else:
            self.subtitle = f"API key error: {res.get('error', 'invalid key')}"
        self.subtitle_signal.emit(self.subtitle)
        self._run_web_state()

    def closeEvent(self, event) -> None:
        self._quit()
        event.accept()


def main(provider: str = "gemini", initial_mode: str = "compact") -> None:
    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    app = QApplication.instance() or QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("victor")
    app.setApplicationDisplayName("VICTOR AI")
    app.setDesktopFileName("victor-ai.desktop")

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
