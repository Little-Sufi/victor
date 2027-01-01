"""P7 tests: Android in-app VICTOR voice engine (no Google popup), local DSP, full-phone controls, and HUD sync."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANDROID_DIR = ROOT / "packaging" / "android" / "VictorCompanion" / "app" / "src" / "main"
JAVA_DIR = ANDROID_DIR / "java" / "com" / "victor" / "assistant"
WEB_DIR = ANDROID_DIR / "assets" / "web"


def test_no_google_native_voice_search_popup_in_android():
    forbidden = ("RecognizerIntent", "ACTION_RECOGNIZE_SPEECH", "SpeechRecognizer")
    offenders: list[str] = []
    for p in ANDROID_DIR.rglob("*"):
        if not p.is_file() or p.suffix not in {".java", ".kt", ".xml", ".js", ".html"}:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        for tok in forbidden:
            if tok in text:
                offenders.append(f"{p.relative_to(ROOT)}:{tok}")
    assert offenders == [], f"Found forbidden Google voice search APIs: {offenders}"


def test_victor_voice_engine_and_local_dsp_present():
    dsp = (JAVA_DIR / "VictorAudioDsp.java").read_text(encoding="utf-8")
    for token in ("metallic_bass", "deep_bass", "radio", "applyEffectPcm16", "resolvePreset", "computeRmsLevel", "wrapPcm16AsWav", "parseWavPcm"):
        assert token in dsp, f"Missing {token} in VictorAudioDsp.java"

    engine = (JAVA_DIR / "VictorVoiceEngine.java").read_text(encoding="utf-8")
    for token in ("AudioRecord", "AudioTrack", "VOICE_COMMUNICATION", "transcribeGemini", "transcribeWhisper", "playWavWithDsp"):
        assert token in engine, f"Missing {token} in VictorVoiceEngine.java"

    main = (JAVA_DIR / "MainActivity.java").read_text(encoding="utf-8")
    for token in ("VictorVoiceEngine", "synthesizeToFile", "playWavWithDsp", "toggleHandsFreeMode", "REQ_MIC_AUTO_LISTEN"):
        assert token in main, f"Missing {token} in MainActivity.java"


def test_full_phone_voice_controls_present():
    acc = (JAVA_DIR / "VictorAccessibilityService.java").read_text(encoding="utf-8")
    for token in ("swipeDirection", "typeText", "pressEnter", "longPressNodeByText", "readScreenSummary", "split_screen", "power_dialog"):
        assert token in acc, f"Missing {token} in VictorAccessibilityService.java"

    core = (JAVA_DIR / "VictorAssistantCore.java").read_text(encoding="utf-8")
    for token in (
        "normalizeVoiceInput",
        "setDoNotDisturb",
        "setRingerMode",
        "handleBrightnessCommand",
        "handleVolumeCommand",
        "composeWhatsApp",
        "composeEmail",
        "APP_ALIASES",
        "CalendarContract",
        "MediaStore",
    ):
        assert token in core, f"Missing {token} in VictorAssistantCore.java"

    manifest = (ANDROID_DIR / "AndroidManifest.xml").read_text(encoding="utf-8")
    assert "android.permission.WRITE_SETTINGS" in manifest
    assert 'android:scheme="tel"' in manifest
    assert 'android:scheme="smsto"' in manifest


def test_android_web_hud_synced_and_bridged():
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert "./android_bridge.js" in index_html
    assert "qwebchannel.js" not in index_html
    assert "./victor_shell.css" in index_html
    assert (WEB_DIR / "aurora_orb.js").is_file()
    assert (WEB_DIR / "victor_shell.css").is_file()

    bridge = (WEB_DIR / "android_bridge.js").read_text(encoding="utf-8")
    assert "window.victorApplyState" in bridge
    assert "startVoiceCapture" in bridge
    assert "toggleHandsFree" in bridge
    assert "setAutonomyMode" in bridge
    assert "saveApiKey" in bridge
    assert "setOrbLocked" in bridge
    assert "centerOrb" in bridge
    assert "setAutoManage" in bridge
    assert "victor-fs-orb-dock" in bridge


def test_top_middle_orb_lock_and_mobile_autopilot():
    overlay = (JAVA_DIR / "VictorOverlayService.java").read_text(encoding="utf-8")
    for token in (
        "CENTER_HORIZONTAL",
        "TopWaveOrbView",
        "dropdownMenu",
        "setOrbLocked",
        "resetToTopMiddle",
        "KEY_ORB_LOCKED",
        "UNLOCK",
        "FULL ORB",
        "AUTO ON",
    ):
        assert token in overlay, f"Missing {token} in VictorOverlayService.java"

    autopilot = (JAVA_DIR / "VictorMobileAutopilot.java").read_text(encoding="utf-8")
    for token in (
        "analyzeIncomingNotification",
        "INJECTION_PATTERN",
        "OTP_PATTERN",
        "runHealthCycle",
        "getSystemAccessAudit",
        "getSummaryReport",
    ):
        assert token in autopilot, f"Missing {token} in VictorMobileAutopilot.java"

    notif = (JAVA_DIR / "VictorNotificationService.java").read_text(encoding="utf-8")
    assert "VictorMobileAutopilot.analyzeIncomingNotification" in notif

    mcp = (JAVA_DIR / "VictorMcpForegroundService.java").read_text(encoding="utf-8")
    assert "VictorMobileAutopilot.startLoop" in mcp
    assert '"/autopilot"' in mcp

    main = (JAVA_DIR / "MainActivity.java").read_text(encoding="utf-8")
    for token in ("maybeAutoStartTopOrb", "applyFullscreenOrbChrome", "toggleOrbLock", "showSystemAccessDialog", "setOrbLocked"):
        assert token in main, f"Missing {token} in MainActivity.java"


def test_v52_api_test_permissions_and_multiwindow_fixes():
    main = (JAVA_DIR / "MainActivity.java").read_text(encoding="utf-8")
    for token in (
        "VICTOR v5.5.0",
        "VictorLiveSession",
        "onAudioTurnResult",
        "onLiveToolAction",
        "onLiveClosed",
        "shouldEngageSpokenInput",
        "stripWakePrefix",
        "followupUntilMs",
        "KEY_ALWAYS_LISTEN",
        "KEY_USER_STOPPED_VOICE",
        "enterOfflineMode",
        "scheduleConnectivityRecovery",
        "testLiveEndpoint",
        "micHandoffExecutor",
        "showAndroidMcpDialog",
        "showApiKeyTestDialog",
        "Test Key",
        "testGeminiApiKey",
        "PasswordTransformationMethod",
        "streamGeminiSpeech",
        "synthesizeGeminiSpeech",
        "speakLocalTtsFallback",
        "sanitizeApiKey",
        "resetGeminiModelCache",
        "AQ.Example",
        "AIzaSyExample",
        "openAppInfoRestrictedSettings",
        "openNotificationListenerSettings",
        "runAutomationSelfTest",
        "openSettingsSafe",
    ):
        assert token in main, f"Missing {token} in MainActivity.java"
    assert "showAiProviderDialog" not in main

    live = (JAVA_DIR / "VictorLiveSession.java").read_text(encoding="utf-8")
    for token in (
        "gemini-live-1",
        "gemini-4-live",
        "BidiGenerateContent",
        "execute_mobile_command",
        "STRICT SELECTIVE LISTENING",
        "AcousticEchoCanceler",
        "NoiseSuppressor",
        "StreamingProcessor",
        "inputAudioTranscription",
        "outputAudioTranscription",
        "toolResponse",
        "interrupted",
        "setTcpNoDelay",
        "LIVE_COOLDOWNS",
        "testLiveEndpoint",
        "FILLER_UTTERANCES",
        "root.has(\"error\")",
        "0.11f",
    ):
        assert token in live, f"Missing {token} in VictorLiveSession.java"

    mcp = (JAVA_DIR / "VictorMcpForegroundService.java").read_text(encoding="utf-8")
    for token in (
        "handleMcpJsonRpc",
        "2025-03-26",
        "tools/list",
        "tools/call",
        "buildMcpToolsList",
        "mobile_command",
        "mobile_ui_tree",
        "mobile_tap",
        "mobile_global_action",
        "saveMcpConfig",
        "readAsciiLine",
        "5.5.0",
    ):
        assert token in mcp, f"Missing {token} in VictorMcpForegroundService.java"

    core = (JAVA_DIR / "VictorAssistantCore.java").read_text(encoding="utf-8")
    for token in (
        "openSettingsSafe",
        "shouldEngageSpokenInput",
        "stripWakePrefix",
        "isNetworkAvailable",
        "getSystemPropertiesReport",
        "testGeminiApiKey",
        "discoverGeminiModels",
        "buildGeminiCandidates",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-3.8-flash",
        "gemini-helium",
        "EXPRESS_BASE",
        "getGeminiBaseUrl",
        "KEY_DISCOVERED_GEMINI_MODEL",
        "sanitizeApiKey",
        "markGeminiModelOverloaded",
        "isRetryableModelStatus",
        "x-goog-api-key",
        "queryIntentActivities",
        "FLAG_ACTIVITY_RESET_TASK_IF_NEEDED",
    ):
        assert token in core, f"Missing {token} in VictorAssistantCore.java"

    dsp = (JAVA_DIR / "VictorAudioDsp.java").read_text(encoding="utf-8")
    for token in (
        "styleDirection",
        "normalizeQuietPcm16",
        "StreamingProcessor",
        "alpha-leader delivery",
        "1.06f",
    ):
        assert token in dsp, f"Missing {token} in VictorAudioDsp.java"

    acc = (JAVA_DIR / "VictorAccessibilityService.java").read_text(encoding="utf-8")
    assert "getBestAppRoot" in acc and "isIgnoredPackage" in acc and "getWindows()" in acc and "isEnabledInSettings" in acc

    voice = (JAVA_DIR / "VictorVoiceEngine.java").read_text(encoding="utf-8")
    for token in (
        "peakLevel",
        "extractErrorMessage",
        "buildGeminiCandidates",
        "normalizeQuietPcm16",
        "executeAudioTurnSingleCall",
        "singleCallGeminiAudio",
        "directed",
        "firstSpeechByte",
        "noiseFloor * 0.96f",
        "totalSpeechFrames < 8",
        "continuousWait",
        "markGeminiModelOverloaded",
        "isRetryableModelStatus",
        "__ERR_RETRY__:",
        "x-goog-api-key",
        "streamGeminiSpeech",
        "StreamingProcessor",
        "audio/l16",
        "synthesizeGeminiSpeech",
        "/v1beta/interactions",
        "gemini-3.8-flash-lite-tts",
        "gemini-3.8-flash-tts",
        "speech_metadata",
        "gemini-2.5-flash-preview-tts",
    ):
        assert token in voice, f"Missing {token} in VictorVoiceEngine.java"
    assert "gemini-2.0-flash" not in voice
    assert "END_SILENCE_MS = 450L" in voice

    pc_live = (ROOT / "core" / "gemini_live.py").read_text(encoding="utf-8")
    assert 'api_version="v1beta"' in pc_live
    assert '"gemini-live-1"' in pc_live
    assert "ALWAYS-ON SELECTIVE LISTENING" in pc_live

    pc_mcp = (ROOT / "core" / "mcp_hub.py").read_text(encoding="utf-8")
    assert "PRESET_MCP_SERVERS" in pc_mcp and "import_mcp_json" in pc_mcp and "export_mcp_json" in pc_mcp

    audit_py = (ROOT / "core" / "audit.py").read_text(encoding="utf-8")
    sec_py = (ROOT / "core" / "security_posture.py").read_text(encoding="utf-8")
    assert "AQ\\." in audit_py and "AQ\\." in sec_py



