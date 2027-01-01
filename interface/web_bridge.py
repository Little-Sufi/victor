"""Qt WebChannel bridge for the embedded VICTOR orb interface."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

try:
    from PySide6.QtCore import QObject, Slot
except ImportError:  # Keep deterministic bridge tests independent of a Qt install.
    class QObject:
        """Small test-only stand-in; the real desktop always uses PySide6."""

    def Slot(*_args: Any, **_kwargs: Any):
        def decorate(function):
            return function

        return decorate


class VictorWebBridge(QObject):
    """Expose only the desktop actions the web HUD needs.

    The bridge deliberately delegates actions back to ``VictorOrb`` so the
    existing provider, permission, and audit paths remain the source of truth.
    """

    def __init__(
        self,
        state_provider: Callable[[], dict[str, Any]],
        on_ready: Callable[[], None],
        on_send_text: Callable[[str], None],
        on_toggle_mute: Callable[[], None],
        on_interrupt: Callable[[], None],
        on_hide: Callable[[], None],
        on_window_mode: Callable[[str], None],
        on_voice_profile: Callable[[str], None],
        on_quit: Callable[[], None],
        on_calibrate_mic: Callable[[], None] | None = None,
        on_wake_up: Callable[[str], None] | None = None,
        on_hibernate: Callable[[], None] | None = None,
        on_sleep_for: Callable[[int], None] | None = None,
        on_set_spoken_language: Callable[[str], None] | None = None,
        on_approve_action: Callable[[str, bool], None] | None = None,
        on_reject_action: Callable[[str, str], None] | None = None,
        on_set_action_speed: Callable[[str], None] | None = None,
        on_set_focus_mode: Callable[[str], None] | None = None,
        on_resume_control: Callable[[], None] | None = None,
        on_answer_dot_question: Callable[[str, str], None] | None = None,
        on_add_dot_goal: Callable[[str], None] | None = None,
        on_ack_usage_pause: Callable[[], None] | None = None,
        on_save_custom_instructions: Callable[[str], None] | None = None,
        on_clear_overlay: Callable[[], None] | None = None,
        on_set_theme: Callable[[str], None] | None = None,
        on_toggle_plugin: Callable[[str, bool], None] | None = None,
        on_set_plugin_policy: Callable[[str, str], None] | None = None,
        on_add_custom_plugin: Callable[[str], None] | None = None,
        on_set_global_auto_analyze: Callable[[bool], None] | None = None,
        on_analyze_plugin_event: Callable[[str, str, str, str], None] | None = None,
        on_toggle_mcp_server: Callable[[str, bool], None] | None = None,
        on_add_mcp_server: Callable[[str], None] | None = None,
        on_remove_mcp_server: Callable[[str], None] | None = None,
        on_set_always_on_top: Callable[[bool], None] | None = None,
        on_set_autonomy_mode: Callable[[str], None] | None = None,
        on_run_victor_briefing: Callable[[], None] | None = None,
        on_save_api_key: Callable[[str, str], None] | None = None,
    ) -> None:
        super().__init__()
        self._state_provider = state_provider
        self._on_ready = on_ready
        self._on_send_text = on_send_text
        self._on_toggle_mute = on_toggle_mute
        self._on_interrupt = on_interrupt
        self._on_hide = on_hide
        self._on_window_mode = on_window_mode
        self._on_voice_profile = on_voice_profile
        self._on_quit = on_quit
        self._on_calibrate_mic = on_calibrate_mic or (lambda: None)
        self._on_wake_up = on_wake_up
        self._on_hibernate = on_hibernate
        self._on_sleep_for = on_sleep_for
        self._on_set_spoken_language = on_set_spoken_language
        self._on_approve_action = on_approve_action
        self._on_reject_action = on_reject_action
        self._on_set_action_speed = on_set_action_speed
        self._on_set_focus_mode = on_set_focus_mode
        self._on_resume_control = on_resume_control
        self._on_answer_dot_question = on_answer_dot_question
        self._on_add_dot_goal = on_add_dot_goal
        self._on_ack_usage_pause = on_ack_usage_pause
        self._on_save_custom_instructions = on_save_custom_instructions
        self._on_clear_overlay = on_clear_overlay
        self._on_set_theme = on_set_theme
        self._on_toggle_plugin = on_toggle_plugin
        self._on_set_plugin_policy = on_set_plugin_policy
        self._on_add_custom_plugin = on_add_custom_plugin
        self._on_set_global_auto_analyze = on_set_global_auto_analyze
        self._on_analyze_plugin_event = on_analyze_plugin_event
        self._on_toggle_mcp_server = on_toggle_mcp_server
        self._on_add_mcp_server = on_add_mcp_server
        self._on_remove_mcp_server = on_remove_mcp_server
        self._on_set_always_on_top = on_set_always_on_top
        self._on_set_autonomy_mode = on_set_autonomy_mode
        self._on_run_victor_briefing = on_run_victor_briefing
        self._on_save_api_key = on_save_api_key

    @Slot(result=str)
    def getState(self) -> str:
        return json.dumps(self._state_provider(), ensure_ascii=False)

    @Slot()
    def ready(self) -> None:
        self._on_ready()

    @Slot(str)
    def sendText(self, text: str) -> None:
        cleaned = (text or "").strip()
        if cleaned:
            self._on_send_text(cleaned)

    @Slot()
    def toggleMute(self) -> None:
        self._on_toggle_mute()

    @Slot()
    def interrupt(self) -> None:
        self._on_interrupt()

    @Slot()
    def wakeUp(self) -> None:
        if self._on_wake_up:
            self._on_wake_up("wake phrase")

    @Slot()
    def hibernate(self) -> None:
        if self._on_hibernate:
            self._on_hibernate()

    @Slot(int)
    def sleepFor(self, seconds: int) -> None:
        duration = max(0, int(seconds))
        if self._on_sleep_for:
            self._on_sleep_for(duration)

    @Slot(str)
    def setSpokenLanguage(self, language: str) -> None:
        if self._on_set_spoken_language:
            self._on_set_spoken_language((language or "en").strip().lower() or "en")

    @Slot()
    def hideWindow(self) -> None:
        self._on_hide()

    @Slot(str)
    def setWindowMode(self, mode: str) -> None:
        self._on_window_mode((mode or "compact").strip().lower())

    @Slot(str)
    def setVoiceProfile(self, profile: str) -> None:
        cleaned = (profile or "").strip().lower()
        if cleaned:
            self._on_voice_profile(cleaned)

    @Slot()
    def quit(self) -> None:
        self._on_quit()

    @Slot()
    def calibrateMicrophone(self) -> None:
        self._on_calibrate_mic()

    @Slot(str)
    def approveAction(self, request_id: str) -> None:
        if self._on_approve_action:
            self._on_approve_action(str(request_id), False)

    @Slot(str, bool)
    def approveActionPersistent(self, request_id: str, persistent: bool = False) -> None:
        if self._on_approve_action:
            self._on_approve_action(str(request_id), bool(persistent))

    @Slot(str)
    def rejectAction(self, request_id: str) -> None:
        if self._on_reject_action:
            self._on_reject_action(str(request_id), "")

    @Slot(str, str)
    def rejectActionWithReason(self, request_id: str, reason: str = "") -> None:
        if self._on_reject_action:
            self._on_reject_action(str(request_id), str(reason))

    @Slot(str)
    def setActionSpeed(self, speed: str) -> None:
        if self._on_set_action_speed:
            self._on_set_action_speed((speed or "balanced").strip().lower())

    @Slot(str)
    def setFocusMode(self, mode: str) -> None:
        if self._on_set_focus_mode:
            self._on_set_focus_mode((mode or "automatic").strip().lower())

    @Slot()
    def resumeControl(self) -> None:
        if self._on_resume_control:
            self._on_resume_control()

    @Slot(str, str)
    def answerDotQuestion(self, question_id: str, answer: str) -> None:
        if self._on_answer_dot_question:
            self._on_answer_dot_question(str(question_id), str(answer))

    @Slot(str)
    def addDotGoal(self, title: str) -> None:
        cleaned = (title or "").strip()
        if cleaned and self._on_add_dot_goal:
            self._on_add_dot_goal(cleaned)

    @Slot()
    def ackUsagePause(self) -> None:
        if self._on_ack_usage_pause:
            self._on_ack_usage_pause()

    @Slot(str)
    def saveCustomInstructions(self, text: str) -> None:
        if self._on_save_custom_instructions:
            self._on_save_custom_instructions(str(text or ""))

    @Slot()
    def clearOverlay(self) -> None:
        if self._on_clear_overlay:
            self._on_clear_overlay()

    @Slot(str)
    def setTheme(self, theme: str) -> None:
        if self._on_set_theme:
            cleaned = (theme or "auto").strip().lower()
            if cleaned not in {"auto", "obsidian", "arc", "daylight"}:
                cleaned = "auto"
            self._on_set_theme(cleaned)

    @Slot(str, bool)
    def togglePlugin(self, plugin_id: str, enabled: bool) -> None:
        if self._on_toggle_plugin:
            self._on_toggle_plugin(str(plugin_id), bool(enabled))

    @Slot(str, str)
    def setPluginPolicy(self, plugin_id: str, policy: str) -> None:
        if self._on_set_plugin_policy:
            self._on_set_plugin_policy(str(plugin_id), str(policy or "draft").strip().lower())

    @Slot(str)
    def addCustomPlugin(self, payload_json: str) -> None:
        if self._on_add_custom_plugin:
            self._on_add_custom_plugin(str(payload_json or "{}"))

    @Slot(bool)
    def setGlobalAutoAnalyze(self, enabled: bool) -> None:
        if self._on_set_global_auto_analyze:
            self._on_set_global_auto_analyze(bool(enabled))

    @Slot(str, str, str, str)
    def analyzePluginEvent(self, plugin_id: str, event_type: str, content: str, sender: str) -> None:
        if self._on_analyze_plugin_event:
            self._on_analyze_plugin_event(str(plugin_id), str(event_type), str(content), str(sender))

    @Slot(str, bool)
    def toggleMcpServer(self, name: str, enabled: bool) -> None:
        if self._on_toggle_mcp_server:
            self._on_toggle_mcp_server(str(name), bool(enabled))

    @Slot(str)
    def addMcpServer(self, payload_json: str) -> None:
        if self._on_add_mcp_server:
            self._on_add_mcp_server(str(payload_json or "{}"))

    @Slot(str)
    def removeMcpServer(self, name: str) -> None:
        if self._on_remove_mcp_server:
            self._on_remove_mcp_server(str(name))

    @Slot(bool)
    def setAlwaysOnTop(self, enabled: bool) -> None:
        if self._on_set_always_on_top:
            self._on_set_always_on_top(bool(enabled))

    @Slot(str)
    def setAutonomyMode(self, mode: str) -> None:
        if self._on_set_autonomy_mode:
            self._on_set_autonomy_mode(str(mode or "assistant").strip().lower())

    @Slot()
    def runVictorBriefing(self) -> None:
        if self._on_run_victor_briefing:
            self._on_run_victor_briefing()

    @Slot(str, str)
    def saveApiKey(self, key_name: str, value: str) -> None:
        if self._on_save_api_key:
            self._on_save_api_key(str(key_name), str(value))
