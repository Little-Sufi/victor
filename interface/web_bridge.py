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
        # Manual wake takes priority over any pending timed sleep.
        self._on_wake_up("wake phrase")

    @Slot()
    def hibernate(self) -> None:
        self._on_hibernate()

    @Slot(int)
    def sleepFor(self, seconds: int) -> None:
        # A zero or negative value means indefinite hibernation until woken.
        duration = max(0, int(seconds))
        self._on_sleep_for(duration)

    @Slot(str)
    def setSpokenLanguage(self, language: str) -> None:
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
