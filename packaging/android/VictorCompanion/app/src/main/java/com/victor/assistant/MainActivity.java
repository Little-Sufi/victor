package com.victor.assistant;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.role.RoleManager;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.Settings;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Full-Screen Immersive Aurora Orb HUD + In-App VICTOR Voice Engine + Top-Middle Orb Controller.
 * Zero Google native voice search popups.
 */
public class MainActivity extends Activity implements VictorVoiceEngine.Listener, VictorLiveSession.Callback {
    private static final int REQ_PERMS = 1002;
    private static final int REQ_ROLE = 1003;
    private static final int REQ_MIC_AUTO_LISTEN = 1004;

    private VictorLocalWebServer webServer;
    private VictorVoiceEngine voiceEngine;
    private VictorLiveSession liveSession;
    private WebView webView;
    private TextToSpeech tts;
    private LinearLayout quickBar;
    private Button micBtn;
    private Button hfBtn;
    private Button lockBtn;
    private final Handler uiHandler = new Handler(Looper.getMainLooper());
    private final AtomicInteger utteranceSeq = new AtomicInteger(0);
    private final java.util.concurrent.ExecutorService micHandoffExecutor =
            java.util.concurrent.Executors.newSingleThreadExecutor();
    private volatile JSONObject cachedTelemetry = new JSONObject();

    private volatile boolean muted = false;
    private volatile boolean handsFreeMode = true;
    private volatile boolean userStoppedVoice = false;
    private volatile boolean offlineMode = false;
    private volatile int consecutiveVoiceErrors = 0;
    private volatile long lastOfflineAlertMs = 0L;
    private volatile boolean recoveryScheduled = false;
    private volatile long followupUntilMs = 0L;
    private volatile String status = "idle";
    private volatile String subtitle = "VICTOR Always-On Ready — say 'Hey Victor' or give a command.";
    private volatile String activeVoice = "Charon";
    private volatile String activeChar = "optimus_prime";
    private volatile String windowMode = "compact";
    private volatile String autonomyMode = "autopilot";
    private volatile boolean alwaysOnTop = true;
    private volatile float inputLevel = 0f;
    private volatile float outputLevel = 0f;
    private long lastLevelPushMs = 0L;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        SharedPreferences initPrefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
        handsFreeMode = initPrefs.getBoolean(VictorAssistantCore.KEY_ALWAYS_LISTEN, true);
        userStoppedVoice = initPrefs.getBoolean(VictorAssistantCore.KEY_USER_STOPPED_VOICE, false);

        webServer = new VictorLocalWebServer(this);
        webServer.start();
        startForegroundService(new Intent(this, VictorMcpForegroundService.class));
        maybeAutoStartTopOrb();

        voiceEngine = new VictorVoiceEngine(this, this);
        liveSession = new VictorLiveSession(this, this);

        tts = new TextToSpeech(this, st -> {
            if (st == TextToSpeech.SUCCESS) {
                tts.setLanguage(Locale.US);
                tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                    @Override
                    public void onStart(String utteranceId) {
                    }

                    @Override
                    public void onDone(String utteranceId) {
                        handleSynthesizedUtterance(utteranceId);
                    }

                    @Override
                    public void onError(String utteranceId) {
                        handleTtsFallbackFinish();
                    }
                });
                applyVoicePersonaTts(activeChar);
            }
        });

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#070B12"));

        // Compact native quick bar stacked ABOVE WebView (hidden automatically in Full-Screen Orb mode).
        quickBar = new LinearLayout(this);
        quickBar.setOrientation(LinearLayout.HORIZONTAL);
        quickBar.setGravity(Gravity.CENTER_VERTICAL | Gravity.END);
        quickBar.setPadding(12, 8, 12, 8);
        quickBar.setBackgroundColor(Color.parseColor("#08131E"));

        TextView badge = new TextView(this);
        badge.setText("VICTOR v5.5.0");
        badge.setTextSize(11f);
        badge.setTextColor(Color.parseColor("#7DD3FC"));
        badge.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        quickBar.addView(badge);

        micBtn = makeQuickBtn("MIC", "#10B981");
        micBtn.setOnClickListener(v -> startVoiceCapture());
        quickBar.addView(micBtn);

        hfBtn = makeQuickBtn(handsFreeMode ? "HF ON" : "HF OFF", handsFreeMode ? "#0EA5E9" : "#334155");
        hfBtn.setOnClickListener(v -> toggleHandsFreeMode());
        quickBar.addView(hfBtn);

        lockBtn = makeQuickBtn(VictorOverlayService.isOrbLocked(this) ? "UNLOCK" : "LOCK",
                VictorOverlayService.isOrbLocked(this) ? "#D97706" : "#334155");
        lockBtn.setOnClickListener(v -> toggleOrbLock());
        quickBar.addView(lockBtn);

        Button orbBtn = makeQuickBtn("ORB", "#0891B2");
        orbBtn.setOnClickListener(v -> toggleFloatingOrb());
        quickBar.addView(orbBtn);

        Button setupBtn = makeQuickBtn("SETUP", "#164E63");
        setupBtn.setOnClickListener(v -> showAndroidControlSheet());
        quickBar.addView(setupBtn);

        root.addView(quickBar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        webView = new WebView(this);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        webView.setBackgroundColor(Color.parseColor("#070B12"));
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                request.grant(request.getResources());
            }
        });
        webView.addJavascriptInterface(new AndroidBridge(), "VictorAndroid");
        webView.loadUrl("http://127.0.0.1:" + VictorLocalWebServer.PORT + "/index.html");
        root.addView(webView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        setContentView(root);
        handleLaunchIntent(getIntent());
        scheduleTelemetryPush();
        startPcSyncLoop();

        // Auto-start always-on selective Live listening ONLY if user didn't stop it and network is up.
        if (handsFreeMode && !userStoppedVoice
                && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                && voiceEngine != null && voiceEngine.hasAudioTranscriptionProvider()) {
            uiHandler.postDelayed(() -> {
                if (handsFreeMode && !userStoppedVoice && !isFinishing() && !muted
                        && (liveSession == null || !liveSession.isActive())
                        && (voiceEngine == null || !voiceEngine.isListening())) {
                    if (VictorAssistantCore.isNetworkAvailable(this)) {
                        startVoiceCapture();
                    } else {
                        enterOfflineMode("No internet connection detected.");
                    }
                }
            }, 650);
        }
    }

    private void maybeAutoStartTopOrb() {
        SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
        boolean wantOverlay = prefs.getBoolean(VictorOverlayService.KEY_OVERLAY_ENABLED, true);
        if (wantOverlay && Settings.canDrawOverlays(this) && !VictorOverlayService.isRunning()) {
            try {
                startForegroundService(new Intent(this, VictorOverlayService.class));
            } catch (Exception ignored) {
            }
        }
    }

    private void applyFullscreenOrbChrome(boolean fullscreen) {
        uiHandler.post(() -> {
            if (quickBar != null) {
                quickBar.setVisibility(fullscreen ? View.GONE : View.VISIBLE);
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                WindowInsetsController ctrl = getWindow().getInsetsController();
                if (ctrl != null) {
                    if (fullscreen) {
                        ctrl.hide(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                        ctrl.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                    } else {
                        ctrl.show(WindowInsets.Type.statusBars() | WindowInsets.Type.navigationBars());
                    }
                }
            } else {
                View decor = getWindow().getDecorView();
                if (fullscreen) {
                    //noinspection deprecation
                    decor.setSystemUiVisibility(
                            View.SYSTEM_UI_FLAG_FULLSCREEN
                                    | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                                    | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                                    | View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
                } else {
                    //noinspection deprecation
                    decor.setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
                }
            }
        });
    }

    private Button makeQuickBtn(String label, String hexBg) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextSize(10f);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor(hexBg));
        b.setPadding(14, 6, 14, 6);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMarginStart(6);
        b.setLayoutParams(lp);
        return b;
    }

    private void updateQuickButtons() {
        uiHandler.post(() -> {
            if (micBtn != null) {
                boolean activeNow = "listening".equals(status)
                        || (liveSession != null && liveSession.isActive())
                        || (voiceEngine != null && voiceEngine.isListening());
                if (activeNow) {
                    micBtn.setText("STOP");
                    micBtn.setBackgroundColor(Color.parseColor("#EF4444"));
                } else {
                    micBtn.setText("MIC");
                    micBtn.setBackgroundColor(Color.parseColor("#10B981"));
                }
            }
            if (hfBtn != null) {
                hfBtn.setText(handsFreeMode ? "HF ON" : "HF OFF");
                hfBtn.setBackgroundColor(Color.parseColor(handsFreeMode ? "#0EA5E9" : "#334155"));
            }
            if (lockBtn != null) {
                boolean locked = VictorOverlayService.isOrbLocked(this);
                lockBtn.setText(locked ? "UNLOCK" : "LOCK");
                lockBtn.setBackgroundColor(Color.parseColor(locked ? "#D97706" : "#334155"));
            }
        });
    }

    private void toggleOrbLock() {
        boolean next = !VictorOverlayService.isOrbLocked(this);
        VictorOverlayService.setOrbLocked(this, next);
        subtitle = next ? "Top-middle orb LOCKED in place." : "Top-middle orb UNLOCKED — drag freely.";
        updateQuickButtons();
        pushStateToHud();
    }

    private void toggleHandsFreeMode() {
        handsFreeMode = !handsFreeMode;
        getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                .edit()
                .putBoolean(VictorAssistantCore.KEY_ALWAYS_LISTEN, handsFreeMode)
                .apply();
        if (liveSession != null) {
            liveSession.setHandsFree(handsFreeMode);
        }
        if (handsFreeMode) {
            setUserStoppedVoice(false);
            offlineMode = false;
            consecutiveVoiceErrors = 0;
            VictorLiveSession.resetCooldowns();
            subtitle = "Always-On ON — say 'Hey Victor' or a command anytime.";
        } else {
            setUserStoppedVoice(true);
            if (liveSession != null && liveSession.isActive()) {
                liveSession.stop("Always-On paused.");
            }
            if (voiceEngine != null && voiceEngine.isListening()) {
                voiceEngine.cancelListening();
            }
            subtitle = "Always-On paused — tap MIC when you want to speak.";
        }
        updateQuickButtons();
        pushStateToHud();
        if (handsFreeMode && (liveSession == null || !liveSession.isActive()) && !voiceEngine.isListening()) {
            startVoiceCapture();
        }
    }

    private void setViewMode(String mode) {
        String clean = mode == null ? "compact" : mode.trim().toLowerCase(Locale.ROOT);
        if ("fullscreen_orb".equals(clean) || "full_orb".equals(clean)) {
            clean = "orb_window";
        }
        windowMode = clean;
        applyFullscreenOrbChrome("orb_window".equals(clean));
        pushStateToHud();
    }

    private void setUserStoppedVoice(boolean stopped) {
        userStoppedVoice = stopped;
        getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                .edit().putBoolean(VictorAssistantCore.KEY_USER_STOPPED_VOICE, stopped).apply();
    }

    private void enterOfflineMode(String reason) {
        String cleanReason = (reason == null || reason.trim().isEmpty())
                ? "Gemini connection unavailable." : reason.trim();
        boolean newlyOffline = !offlineMode;
        offlineMode = true;
        status = "idle";
        subtitle = "OFFLINE MODE (" + cleanReason + ") — Local voice & phone commands active.";
        inputLevel = 0f;
        updateQuickButtons();
        pushStateToHud();

        long now = System.currentTimeMillis();
        if (newlyOffline || (now - lastOfflineAlertMs) > 60000L) {
            lastOfflineAlertMs = now;
            VictorOverlayService.notifyConnectionAlert(
                    this,
                    "VICTOR Gemini Connection Lost",
                    cleanReason + " Local phone commands & offline voice remain active.");
            if (!muted && newlyOffline) {
                uiHandler.post(() -> speakLocalImmediate("Gemini connection lost. Switching to local offline mode, Sir."));
            }
        }
        scheduleConnectivityRecovery();
    }

    private void scheduleConnectivityRecovery() {
        if (recoveryScheduled || isFinishing()) {
            return;
        }
        recoveryScheduled = true;
        uiHandler.postDelayed(() -> {
            recoveryScheduled = false;
            if (isFinishing() || !offlineMode) {
                return;
            }
            new Thread(() -> {
                if (VictorAssistantCore.isNetworkAvailable(this)) {
                    VictorLiveSession.resetCooldowns();
                    offlineMode = false;
                    consecutiveVoiceErrors = 0;
                    VictorOverlayService.notifyConnectionAlert(
                            this,
                            "VICTOR Connection Restored",
                            "Internet is back online — Gemini Live voice ready.");
                    subtitle = "Connection restored — Gemini Live ready.";
                    pushStateToHud();
                    if (handsFreeMode && !userStoppedVoice && !muted && !isFinishing()
                            && (liveSession == null || !liveSession.isActive())
                            && (voiceEngine == null || !voiceEngine.isListening())) {
                        uiHandler.post(this::startVoiceCapture);
                    }
                } else {
                    scheduleConnectivityRecovery();
                }
            }, "victor-net-recovery").start();
        }, 20000L);
    }

    private void speakLocalImmediate(String msg) {
        if (tts == null || muted || msg == null || msg.trim().isEmpty()) {
            return;
        }
        int seqSnap = utteranceSeq.incrementAndGet();
        File wavFile = new File(getCacheDir(), "victor_dsp_" + seqSnap + ".wav");
        speakLocalTtsFallback(msg, seqSnap, wavFile);
    }

    private void scheduleTelemetryPush() {
        Thread telemetryThread = new Thread(() -> {
            while (!isFinishing()) {
                try {
                    cachedTelemetry = VictorAssistantCore.getTelemetry(this);
                    uiHandler.post(this::pushStateToHud);
                    Thread.sleep(2000L);
                } catch (InterruptedException e) {
                    break;
                } catch (Exception ignored) {
                }
            }
        }, "victor-telemetry");
        telemetryThread.setDaemon(true);
        telemetryThread.start();
    }

    private String buildStateJson() {
        JSONObject state = new JSONObject();
        try {
            JSONObject tel = cachedTelemetry;
            SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
            String aiProv = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").toLowerCase(Locale.ROOT);
            String aiKey = prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, "").trim();
            String gemKey = prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, "").trim();
            boolean geminiSet = !gemKey.isEmpty() || ("gemini".equals(aiProv) && !aiKey.isEmpty());
            boolean locked = VictorOverlayService.isOrbLocked(this);
            boolean autoManage = VictorMobileAutopilot.isEnabled(this);

            VictorOverlayService.pushState(status, Math.max(inputLevel, outputLevel), locked, autoManage);

            state.put("provider", VictorPcLinkClient.isPaired(this) ? ("pc+" + aiProv) : aiProv);
            state.put("status", status);
            state.put("subtitle", subtitle);
            state.put("muted", muted);
            state.put("hibernating", false);
            state.put("always_on_top", alwaysOnTop);
            state.put("orb_locked", locked);
            state.put("auto_manage", autoManage);
            state.put("link", offlineMode ? "OFFLINE · LOCAL"
                    : (VictorPcLinkClient.isPaired(this) ? "ONLINE · PC PAIRED" : "ONLINE"));
            state.put("window_mode", windowMode);
            state.put("active_character", activeChar);
            state.put("voice", activeVoice);
            state.put("spoken_language", "en");
            state.put("input_level", inputLevel);
            state.put("output_level", outputLevel);
            state.put("hands_free", handsFreeMode);
            state.put("cpu_percent", tel.optInt("cpu_percent", 0));
            state.put("ram_percent", tel.optInt("ram_percent", 0));
            state.put("ram_used", tel.optString("ram_used", "2.0 GB"));
            state.put("ram_total", tel.optString("ram_total", "8.0 GB"));
            state.put("disk_percent", tel.optInt("disk_percent", 40));
            state.put("disk_free", tel.optString("disk_free", "32 GB free"));
            state.put("battery", tel.optInt("battery_percent", 100) + "%");
            state.put("load_avg", "Android " + tel.optString("android_version", "14"));
            state.put("mcp_tools", 32);
            state.put("mcp_active", 3);
            state.put("mcp_total", 3);
            state.put("skills_count", 6);
            state.put("api_keys", new JSONObject().put("gemini", geminiSet));
            state.put("arbiter", new JSONObject()
                    .put("paused", false)
                    .put("action_speed", "fast")
                    .put("focus_mode", "automatic"));
            state.put("autopilot", new JSONObject()
                    .put("mode", autoManage ? autonomyMode : "observer")
                    .put("digest", VictorMobileAutopilot.getLastDigest()));
        } catch (Exception ignored) {
        }
        return state.toString();
    }

    private void pushStateToHud() {
        if (webView == null) {
            return;
        }
        final String json = buildStateJson();
        uiHandler.post(() -> {
            if (webView != null) {
                webView.evaluateJavascript("window.__victorPushState && window.__victorPushState(" + JSONObject.quote(json) + ");", null);
            }
        });
    }

    private void pushLevelsThrottled() {
        VictorOverlayService.pushState(
                status,
                Math.max(inputLevel, outputLevel),
                VictorOverlayService.isOrbLocked(this),
                VictorMobileAutopilot.isEnabled(this));
        long now = System.currentTimeMillis();
        if (now - lastLevelPushMs < 75L) {
            return;
        }
        lastLevelPushMs = now;
        pushStateToHud();
    }

    // VictorVoiceEngine.Listener callbacks
    @Override
    public void onStateChanged(String newStatus, String newSubtitle) {
        status = newStatus;
        subtitle = newSubtitle;
        updateQuickButtons();
        pushStateToHud();
        // NEVER blink/restart the mic in a tight 320ms loop on silence timeouts or errors.
        // Only re-arm quiet local-gated wait after a normal completed silent check when healthy.
        if ("idle".equals(newStatus) && handsFreeMode && !userStoppedVoice && !offlineMode && !muted && !isFinishing()) {
            String msg = newSubtitle == null ? "" : newSubtitle;
            boolean userCancelled = msg.contains("cancelled") || msg.contains("Stopped");
            boolean noSpeechOrShort = msg.contains("No clear speech") || msg.contains("Audio too short") || msg.contains("not addressed");
            if (!userCancelled && noSpeechOrShort) {
                uiHandler.postDelayed(() -> {
                    if (handsFreeMode && !userStoppedVoice && !offlineMode && !muted && !isFinishing()
                            && (liveSession == null || !liveSession.isActive())
                            && (voiceEngine == null || !voiceEngine.isListening())) {
                        voiceEngine.startListening(true);
                    }
                }, 800L);
            }
        }
    }

    @Override
    public void onInputLevel(float level) {
        inputLevel = level;
        pushLevelsThrottled();
    }

    @Override
    public void onOutputLevel(float level) {
        outputLevel = level;
        pushLevelsThrottled();
    }

    @Override
    public void onTranscript(String transcript) {
        consecutiveVoiceErrors = 0;
        offlineMode = false;
        boolean inFollowup = System.currentTimeMillis() < followupUntilMs;
        if (handsFreeMode && !VictorAssistantCore.shouldEngageSpokenInput(transcript, inFollowup)) {
            subtitle = "Listening silently (not addressed to VICTOR).";
            pushStateToHud();
            uiHandler.postDelayed(() -> {
                if (handsFreeMode && !userStoppedVoice && !offlineMode && !muted && !isFinishing() && !voiceEngine.isListening()) {
                    voiceEngine.startListening(true);
                }
            }, 400L);
            return;
        }
        String cleanCmd = VictorAssistantCore.stripWakePrefix(transcript);
        followupUntilMs = System.currentTimeMillis() + 10000L;
        status = "thinking";
        subtitle = "🎤 You: " + cleanCmd;
        pushStateToHud();
        runAssistantCommand(cleanCmd);
    }

    @Override
    public void onAudioTurnResult(String heard, String cmd, String reply) {
        consecutiveVoiceErrors = 0;
        offlineMode = false;
        boolean inFollowup = System.currentTimeMillis() < followupUntilMs;
        String effectiveHeard = heard == null ? "" : heard.trim();
        // STRICT WAKE CHECK: NEVER bypass wake-word/directed check just because model filled cmd!
        if (handsFreeMode && !VictorAssistantCore.shouldEngageSpokenInput(effectiveHeard, inFollowup)) {
            status = "idle";
            subtitle = "Listening silently (not addressed to VICTOR).";
            pushStateToHud();
            uiHandler.postDelayed(() -> {
                if (handsFreeMode && !userStoppedVoice && !offlineMode && !muted && !isFinishing() && !voiceEngine.isListening()) {
                    voiceEngine.startListening(true);
                }
            }, 400L);
            return;
        }
        followupUntilMs = System.currentTimeMillis() + 10000L;
        String strippedHeard = VictorAssistantCore.stripWakePrefix(effectiveHeard);
        if (!strippedHeard.isEmpty() && handleLocalUiVoiceCommand(strippedHeard)) {
            return;
        }
        status = "thinking";
        subtitle = !strippedHeard.isEmpty() ? ("🎤 " + strippedHeard) : "Executing command…";
        pushStateToHud();
        new Thread(() -> {
            String spoken = reply == null ? "" : reply.trim();
            if (cmd != null && !cmd.isEmpty()) {
                String actionOut = VictorAssistantCore.executeNaturalCommand(this, cmd);
                if (spoken.isEmpty()) {
                    spoken = actionOut;
                }
            }
            if (spoken.isEmpty() && !strippedHeard.isEmpty()) {
                spoken = VictorAssistantCore.executeNaturalCommand(this, strippedHeard);
            }
            final String finalSay = spoken;
            followupUntilMs = System.currentTimeMillis() + 10000L;
            status = "speaking";
            subtitle = "VICTOR: " + finalSay;
            pushStateToHud();
            uiHandler.post(() -> speakVictorDsp(finalSay));
        }, "victor-single-audio-cmd").start();
    }

    @Override
    public void onError(String message) {
        consecutiveVoiceErrors++;
        inputLevel = 0f;
        String msg = message == null ? "Voice connection error." : message;
        String low = msg.toLowerCase(Locale.ROOT);
        boolean hardNetOrKey = low.contains("no internet") || low.contains("dns") || low.contains("invalid gemini")
                || low.contains("api key") || low.contains("unavailable") || !VictorAssistantCore.isNetworkAvailable(this);
        if (hardNetOrKey || consecutiveVoiceErrors >= 2) {
            // Circuit breaker: stop blinking the mic endlessly, notify user, switch to local offline voice!
            enterOfflineMode(msg);
            return;
        }
        status = "idle";
        subtitle = msg;
        updateQuickButtons();
        pushStateToHud();
    }

    // VictorLiveSession.Callback (real-time full-duplex WebSocket)
    @Override
    public void onLiveState(String newStatus, String newSubtitle) {
        if ("listening".equals(newStatus) || "speaking".equals(newStatus)) {
            consecutiveVoiceErrors = 0;
            offlineMode = false;
        }
        status = newStatus;
        subtitle = newSubtitle;
        updateQuickButtons();
        pushStateToHud();
    }

    @Override
    public void onLiveInputLevel(float level) {
        inputLevel = level;
        pushLevelsThrottled();
    }

    @Override
    public void onLiveOutputLevel(float level) {
        outputLevel = level;
        pushLevelsThrottled();
    }

    @Override
    public void onLiveToolAction(String command, String result) {
        subtitle = "⚡ " + command + " → " + result;
        pushStateToHud();
    }

    @Override
    public void onLiveClosed(boolean fallbackRecommended, String reason) {
        inputLevel = 0f;
        outputLevel = 0f;
        if (fallbackRecommended && !isFinishing() && !muted && !userStoppedVoice) {
            String low = reason == null ? "" : reason.toLowerCase(Locale.ROOT);
            boolean hardFail = low.contains("no internet") || low.contains("dns") || low.contains("401")
                    || low.contains("403") || low.contains("invalid") || !VictorAssistantCore.isNetworkAvailable(this);
            if (hardFail) {
                enterOfflineMode(reason);
                return;
            }
            if (voiceEngine != null && !voiceEngine.isListening()) {
                status = "listening";
                subtitle = "Live paused (" + reason + ") — using quiet local-gate voice fallback.";
                updateQuickButtons();
                pushStateToHud();
                VictorOverlayService.notifyConnectionAlert(
                        this,
                        "VICTOR Live Fallback Active",
                        (reason == null ? "Live WS unavailable." : reason) + " Using quiet local-gate fallback.");
                uiHandler.post(() -> voiceEngine.startListening(true));
                return;
            }
        }
        status = "idle";
        if (reason != null && !reason.isEmpty()) {
            subtitle = reason;
        }
        updateQuickButtons();
        pushStateToHud();
    }

    private void speakVictorDsp(String text) {
        if (muted || text == null || text.trim().isEmpty()) {
            handleTtsFallbackFinish();
            return;
        }
        String clean = text
                .replaceAll("```[\\s\\S]*?```", " Code block generated. ")
                .replaceAll("[#*`_>~]", " ")
                .replaceAll("\\s+", " ")
                .trim();
        if (clean.length() > 750) {
            clean = clean.substring(0, 750);
        }
        final String spokenText = clean;
        final int seqSnap = utteranceSeq.incrementAndGet();
        final VictorAudioDsp.VoicePreset preset = VictorAudioDsp.resolvePreset(activeChar);
        final File wavFile = new File(getCacheDir(), "victor_dsp_" + seqSnap + ".wav");

        // Fast-path local on-device TTS when offline (zero 36-second API wait!).
        if (!offlineMode && VictorAssistantCore.isNetworkAvailable(this)
                && voiceEngine != null && voiceEngine.hasGeminiKey()) {
            new Thread(() -> {
                if (voiceEngine.streamGeminiSpeech(spokenText, preset, this::handleTtsFallbackFinish)) {
                    return;
                }
                if (muted || utteranceSeq.get() != seqSnap) {
                    return;
                }
                boolean ok = voiceEngine.synthesizeGeminiSpeech(spokenText, preset, wavFile);
                if (muted || utteranceSeq.get() != seqSnap) {
                    if (wavFile.exists()) {
                        //noinspection ResultOfMethodCallIgnored
                        wavFile.delete();
                    }
                    return;
                }
                if (ok && wavFile.exists() && wavFile.length() > 44) {
                    voiceEngine.playWavWithDsp(wavFile, preset.dspEffect, this::handleTtsFallbackFinish);
                } else {
                    uiHandler.post(() -> {
                        if (!muted && utteranceSeq.get() == seqSnap) {
                            speakLocalTtsFallback(spokenText, seqSnap, wavFile);
                        }
                    });
                }
            }, "victor-gemini-tts").start();
            return;
        }
        speakLocalTtsFallback(spokenText, seqSnap, wavFile);
    }

    private void speakLocalTtsFallback(String clean, int seqSnap, File wavFile) {
        if (tts == null || muted || utteranceSeq.get() != seqSnap) {
            handleTtsFallbackFinish();
            return;
        }
        String uttId = "victor_dsp_" + seqSnap;
        int res = tts.synthesizeToFile(clean, null, wavFile, uttId);
        if (res != TextToSpeech.SUCCESS) {
            tts.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "victor_direct_" + uttId);
            uiHandler.postDelayed(this::handleTtsFallbackFinish, Math.max(1800, clean.length() * 55L));
        } else {
            uiHandler.postDelayed(() -> {
                if (utteranceSeq.get() == seqSnap && "speaking".equals(status) && outputLevel == 0f) {
                    handleTtsFallbackFinish();
                }
            }, Math.max(6000L, clean.length() * 45L));
        }
    }

    private void handleSynthesizedUtterance(String utteranceId) {
        if (utteranceId == null || !utteranceId.startsWith("victor_dsp_")) {
            return;
        }
        if (muted) {
            handleTtsFallbackFinish();
            return;
        }
        File wavFile = new File(getCacheDir(), utteranceId + ".wav");
        if (!wavFile.exists() || wavFile.length() < 44) {
            handleTtsFallbackFinish();
            return;
        }
        VictorAudioDsp.VoicePreset preset = VictorAudioDsp.resolvePreset(activeChar);
        voiceEngine.playWavWithDsp(wavFile, preset.dspEffect, this::handleTtsFallbackFinish);
    }

    private void handleTtsFallbackFinish() {
        outputLevel = 0f;
        if (!voiceEngine.isListening()) {
            status = "idle";
            updateQuickButtons();
            pushStateToHud();
            if (handsFreeMode && !userStoppedVoice && !offlineMode && !muted && !isFinishing()) {
                uiHandler.postDelayed(() -> {
                    if (handsFreeMode && !userStoppedVoice && !offlineMode && !voiceEngine.isListening() && !isFinishing()) {
                        voiceEngine.startListening(true);
                    }
                }, 600L);
            }
        }
    }

    private boolean handleLocalUiVoiceCommand(String raw) {
        String lower = VictorAssistantCore.normalizeVoiceInput(raw).toLowerCase(Locale.ROOT);
        if (lower.equals("hands free on") || lower.equals("enable hands free") || lower.equals("continuous listening")) {
            handsFreeMode = true;
            updateQuickButtons();
            announceLocal("Hands-free continuous listening enabled.");
            return true;
        }
        if (lower.equals("hands free off") || lower.equals("disable hands free") || lower.equals("stop listening")) {
            handsFreeMode = false;
            voiceEngine.cancelListening();
            updateQuickButtons();
            announceLocal("Hands-free mode disabled.");
            return true;
        }
        if (lower.equals("lock orb") || lower.equals("pin orb") || lower.equals("orb lock")) {
            VictorOverlayService.setOrbLocked(this, true);
            updateQuickButtons();
            announceLocal("Top-middle orb locked in place.");
            return true;
        }
        if (lower.equals("unlock orb") || lower.equals("unpin orb") || lower.equals("orb unlock")) {
            VictorOverlayService.setOrbLocked(this, false);
            updateQuickButtons();
            announceLocal("Top-middle orb unlocked.");
            return true;
        }
        if (lower.equals("center orb") || lower.equals("reset orb") || lower.contains("orb top middle")) {
            VictorOverlayService.centerOrb();
            announceLocal("Centered orb at top-middle.");
            return true;
        }
        if (lower.equals("mute victor") || lower.equals("quiet victor")) {
            muted = true;
            stopAllSpeech();
            announceLocal("VICTOR voice muted.");
            return true;
        }
        if (lower.equals("unmute victor") || lower.equals("speak again")) {
            muted = false;
            announceLocal("VICTOR voice active.");
            return true;
        }
        if ((lower.contains("floating orb") || lower.contains("top orb")) && (lower.contains("show") || lower.contains("on") || lower.contains("enable"))) {
            uiHandler.post(() -> {
                if (!VictorOverlayService.isRunning()) toggleFloatingOrb();
            });
            return true;
        }
        if ((lower.contains("floating orb") || lower.contains("top orb")) && (lower.contains("hide") || lower.contains("off") || lower.contains("close"))) {
            uiHandler.post(() -> {
                if (VictorOverlayService.isRunning()) toggleFloatingOrb();
            });
            return true;
        }
        if (lower.contains("full screen orb") || lower.contains("fullscreen orb") || lower.equals("open big orb") || lower.equals("big orb")) {
            setViewMode("orb_window");
            announceLocal("Full-screen orb mode active.");
            return true;
        }
        if (lower.equals("open dashboard") || lower.equals("show dashboard") || lower.equals("exit full screen")) {
            setViewMode("expanded_pill");
            announceLocal("Dashboard ready.");
            return true;
        }
        if (lower.startsWith("switch voice to ") || lower.startsWith("change voice to ") || lower.startsWith("use voice ")) {
            String target = lower.replaceFirst("^(switch voice to|change voice to|use voice)\\s+", "").trim();
            VictorAudioDsp.VoicePreset preset = VictorAudioDsp.resolvePreset(target);
            activeChar = preset.key;
            activeVoice = preset.providerVoice;
            applyVoicePersonaTts(activeChar);
            announceLocal("Voice persona switched to " + activeChar.replace("_", " ") + ".");
            return true;
        }
        return false;
    }

    private void announceLocal(String msg) {
        status = "speaking";
        subtitle = "VICTOR: " + msg;
        pushStateToHud();
        uiHandler.post(() -> speakVictorDsp(msg));
    }

    private void runAssistantCommand(String text) {
        if (text == null || text.trim().isEmpty()) {
            return;
        }
        if (handleLocalUiVoiceCommand(text)) {
            return;
        }
        status = "thinking";
        subtitle = "Executing: " + text;
        pushStateToHud();

        new Thread(() -> {
            String result = VictorAssistantCore.executeNaturalCommand(this, text);
            status = "speaking";
            subtitle = "VICTOR: " + result;
            pushStateToHud();
            uiHandler.post(() -> speakVictorDsp(result));
        }, "victor-cmd-exec").start();
    }

    private void stopAllSpeech() {
        utteranceSeq.incrementAndGet();
        if (voiceEngine != null) {
            voiceEngine.stopPlayback();
        }
        if (tts != null) {
            tts.stop();
        }
        outputLevel = 0f;
    }

    private void startPcSyncLoop() {
        Thread t = new Thread(() -> {
            while (!isFinishing()) {
                try {
                    Thread.sleep(5000);
                    if (!VictorPcLinkClient.isPaired(this)) {
                        continue;
                    }
                    org.json.JSONArray tasks = VictorPcLinkClient.syncTelemetryAndPoll(this);
                    for (int i = 0; i < tasks.length(); i++) {
                        JSONObject task = tasks.optJSONObject(i);
                        if (task == null) continue;
                        String act = task.optString("action", "");
                        JSONObject payload = task.optJSONObject("payload");
                        if ("speak".equalsIgnoreCase(act) && payload != null) {
                            String say = payload.optString("text", "");
                            if (!say.isEmpty()) {
                                subtitle = "VICTOR: [PC] " + say;
                                pushStateToHud();
                                uiHandler.post(() -> speakVictorDsp(say));
                            }
                        } else if ("command".equalsIgnoreCase(act) && payload != null) {
                            String c = payload.optString("command", "");
                            if (!c.isEmpty()) {
                                String out = VictorAssistantCore.executeNaturalCommand(this, c);
                                VictorPcLinkClient.sendDataToPc(this, "Mobile Task Output", out);
                            }
                        }
                    }
                } catch (InterruptedException e) {
                    break;
                } catch (Exception ignored) {
                }
            }
        }, "victor-pc-sync");
        t.setDaemon(true);
        t.start();
    }

    private void applyVoicePersonaTts(String persona) {
        VictorAudioDsp.VoicePreset preset = VictorAudioDsp.resolvePreset(persona);
        activeChar = preset.key;
        activeVoice = preset.providerVoice;
        if (tts == null) {
            return;
        }
        try {
            if (tts.getVoices() != null) {
                for (Voice v : tts.getVoices()) {
                    String n = v.getName().toLowerCase(Locale.ROOT);
                    if (v.getLocale() != null && "en".equalsIgnoreCase(v.getLocale().getLanguage())
                            && (n.contains("iom") || n.contains("iol") || n.contains("male") || n.contains("-b-") || n.contains("-d-"))) {
                        tts.setVoice(v);
                        break;
                    }
                }
            }
        } catch (Exception ignored) {
        }
        tts.setPitch(preset.pitch);
        tts.setSpeechRate(preset.speechRate);
    }

    private void startVoiceCapture() {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            subtitle = "Grant Microphone permission for VICTOR's standalone voice listener.";
            pushStateToHud();
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC_AUTO_LISTEN);
            return;
        }
        if (voiceEngine == null) {
            return;
        }
        if (liveSession != null && liveSession.isActive()) {
            setUserStoppedVoice(true);
            liveSession.stop("Live session stopped.");
            return;
        }
        if (voiceEngine.isListening()) {
            // Second tap during active REST capture sends utterance immediately; if silent, stops cleanly.
            setUserStoppedVoice(true);
            voiceEngine.cancelListening();
            return;
        }
        if (!voiceEngine.hasAudioTranscriptionProvider()) {
            subtitle = "Paste & test your Gemini API key to activate VICTOR's live voice engine.";
            pushStateToHud();
            showApiKeyTestDialog();
            return;
        }
        setUserStoppedVoice(false);
        consecutiveVoiceErrors = 0;
        VictorLiveSession.resetCooldowns();
        if (!VictorAssistantCore.isNetworkAvailable(this)) {
            enterOfflineMode("No internet connection detected.");
            return;
        }
        offlineMode = false;
        if (liveSession != null && liveSession.hasGeminiKey() && !muted) {
            stopAllSpeech();
            boolean started = liveSession.start(VictorAudioDsp.resolvePreset(activeChar), handsFreeMode);
            if (started) {
                updateQuickButtons();
                return;
            }
        }
        voiceEngine.startListening(handsFreeMode);
    }

    private void toggleFloatingOrb() {
        if (!Settings.canDrawOverlays(this)) {
            openOverlaySettings();
            subtitle = "Enable 'Display over other apps' for VICTOR, then tap ORB again.";
            pushStateToHud();
            return;
        }
        Intent svc = new Intent(this, VictorOverlayService.class);
        if (VictorOverlayService.isRunning()) {
            getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                    .edit().putBoolean(VictorOverlayService.KEY_OVERLAY_ENABLED, false).apply();
            stopService(svc);
            subtitle = "Top-middle Orb hidden.";
        } else {
            getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                    .edit().putBoolean(VictorOverlayService.KEY_OVERLAY_ENABLED, true).apply();
            startForegroundService(svc);
            subtitle = "Top-middle Orb active above all apps.";
            moveTaskToBack(true);
        }
        pushStateToHud();
    }

    private void openAppInfoRestrictedSettings() {
        Intent appInfo = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:" + getPackageName()));
        VictorAssistantCore.openSettingsSafe(this, appInfo, new Intent(Settings.ACTION_SETTINGS));
        subtitle = "In App Info: tap ⋮ (top-right) -> Allow restricted settings, then enable Accessibility.";
        pushStateToHud();
    }

    private void openOverlaySettings() {
        VictorAssistantCore.openSettingsSafe(this,
                new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName())),
                new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
    }

    private void openNotificationListenerSettings() {
        Intent primary = new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Intent detail = new Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS)
                    .putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME,
                            new android.content.ComponentName(this, VictorNotificationService.class).flattenToString());
            VictorAssistantCore.openSettingsSafe(this, detail, primary);
        } else {
            VictorAssistantCore.openSettingsSafe(this, primary, new Intent(Settings.ACTION_SETTINGS));
        }
    }

    private void openWriteSettings() {
        VictorAssistantCore.openSettingsSafe(this,
                new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + getPackageName())),
                new Intent(Settings.ACTION_DISPLAY_SETTINGS));
    }

    private void showSystemAccessDialog() {
        boolean overlay = Settings.canDrawOverlays(this);
        boolean access = VictorAccessibilityService.getInstance() != null;
        boolean notif = VictorNotificationService.getInstance() != null;
        boolean mic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean call = checkSelfPermission(Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;
        boolean contacts = checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED;
        boolean camera = checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
        boolean writeSet = Settings.System.canWrite(this);
        android.app.NotificationManager nm = (android.app.NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
        boolean dnd = nm != null && nm.isNotificationPolicyAccessGranted();
        PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
        boolean battEx = pm != null && pm.isIgnoringBatteryOptimizations(getPackageName());

        String[] items = new String[]{
                "Unlock Restricted Settings (App Info -> ⋮ -> Allow)",
                flag(overlay) + " Top-Middle Orb Overlay (tap to open)",
                flag(access) + " Accessibility Automation (tap to open)",
                flag(notif) + " Notification Hub & Auto-Triage (tap to open)",
                flag(dnd) + " Do Not Disturb & Ringer Mode (tap to open)",
                flag(writeSet) + " Brightness / Modify Settings (tap to open)",
                flag(battEx) + " Unrestricted Background / Battery (tap to open)",
                "Default Digital Assistant (tap to assign VICTOR)",
                flag(mic && call && contacts && camera) + " Runtime Perms: Mic/Call/Contacts/Cam (tap)",
                "Run Live Automation Self-Test"
        };

        new AlertDialog.Builder(this)
                .setTitle("Permissions & System Access (Tap Any Row)")
                .setItems(items, (dialog, which) -> {
                    switch (which) {
                        case 0:
                            openAppInfoRestrictedSettings();
                            break;
                        case 1:
                            openOverlaySettings();
                            break;
                        case 2:
                            VictorAssistantCore.openSettingsSafe(this,
                                    new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS),
                                    new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + getPackageName())));
                            break;
                        case 3:
                            openNotificationListenerSettings();
                            break;
                        case 4:
                            VictorAssistantCore.openSettingsSafe(this,
                                    new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS),
                                    new Intent(Settings.ACTION_SOUND_SETTINGS));
                            break;
                        case 5:
                            openWriteSettings();
                            break;
                        case 6:
                            requestIgnoreBatteryOptimizations();
                            break;
                        case 7:
                            requestAssistantRole();
                            break;
                        case 8:
                            requestAllRuntimePermissions();
                            break;
                        case 9:
                            runAutomationSelfTest();
                            break;
                    }
                })
                .setNegativeButton("Close", null)
                .show();
    }

    private void runAutomationSelfTest() {
        VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
        boolean a11ySettingOn = VictorAccessibilityService.isEnabledInSettings(this);
        String netType = VictorAssistantCore.getNetworkTypeLabel(this);
        StringBuilder msg = new StringBuilder();
        if (acc == null) {
            if (a11ySettingOn) {
                msg.append("Accessibility is ON in Settings, but Android killed/disconnected the binding!\n")
                        .append("Fix: Toggle 'VICTOR System Automation' OFF then ON in Accessibility Settings, and set Battery to Unrestricted.\n\n");
            } else {
                msg.append("Accessibility Service is OFF.\n")
                        .append("1) Unlock Restricted Settings -> App Info -> ⋮ -> Allow restricted settings.\n")
                        .append("2) Enable 'VICTOR System Automation' in Accessibility Settings.\n\n");
            }
        } else {
            msg.append("Accessibility Service is LIVE!\n\nScreen read test:\n")
                    .append(acc.readScreenSummary()).append("\n\n");
        }
        msg.append("Network: ").append(netType)
                .append(offlineMode ? " (Offline/Local Fallback)" : " (Online)").append("\n")
                .append("Live WS Active: ").append(liveSession != null && liveSession.isActive() ? "YES" : "NO").append("\n\n")
                .append(VictorAssistantCore.getSystemPropertiesReport(this));
        new AlertDialog.Builder(this)
                .setTitle("Automation & System Self-Test")
                .setMessage(msg.toString())
                .setPositiveButton("Open Permissions", (d, w) -> showSystemAccessDialog())
                .setNegativeButton("OK", null)
                .show();
    }

    private static String flag(boolean ok) {
        return ok ? "[ON]" : "[OFF]";
    }

    private void requestIgnoreBatteryOptimizations() {
        try {
            PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
            if (pm != null && !pm.isIgnoringBatteryOptimizations(getPackageName())) {
                VictorAssistantCore.openSettingsSafe(this,
                        new Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:" + getPackageName())),
                        new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS));
            } else {
                subtitle = "Unrestricted background execution is already enabled.";
                pushStateToHud();
            }
        } catch (Exception e) {
            VictorAssistantCore.openSettingsSafe(this,
                    new Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS),
                    new Intent(Settings.ACTION_SETTINGS));
        }
    }

    private void showAndroidControlSheet() {
        boolean locked = VictorOverlayService.isOrbLocked(this);
        boolean autoOn = VictorMobileAutopilot.isEnabled(this);
        String[] options = new String[]{
                "API Key & Test (Gemini REST + Live WS)",
                "Permissions & System Access (Interactive)",
                "Unlock Restricted Settings (Android 13+ App Info)",
                "Full-Screen Immersive Orb Mode",
                locked ? "Unlock Top-Middle Orb Position" : "Lock Top-Middle Orb Position",
                "Center Orb at Top-Middle",
                autoOn ? "Pause Auto-Manage Mobile Tasks (ON)" : "Enable Auto-Manage Mobile Tasks (OFF)",
                "View Mobile Tasks & Auto-Reply Drafts",
                "Run Live Automation & System Self-Test",
                "MCP Servers & Plugins (JSON Import / Test)",
                "Pair with PC VICTOR (6-Digit Security Code)",
                "Run Network Port / HTTP Security Scan",
                "Open Neural Architecture 3D Viewer"
        };
        new AlertDialog.Builder(this)
                .setTitle("VICTOR v5.5.0 Controls")
                .setItems(options, (dialog, which) -> {
                    switch (which) {
                        case 0:
                            showApiKeyTestDialog();
                            break;
                        case 1:
                            showSystemAccessDialog();
                            break;
                        case 2:
                            openAppInfoRestrictedSettings();
                            break;
                        case 3:
                            setViewMode("orb_window");
                            break;
                        case 4:
                            toggleOrbLock();
                            break;
                        case 5:
                            VictorOverlayService.centerOrb();
                            subtitle = "Orb centered at top-middle.";
                            pushStateToHud();
                            break;
                        case 6:
                            VictorMobileAutopilot.setEnabled(this, !autoOn);
                            subtitle = !autoOn ? "Auto-manage mobile tasks enabled." : "Auto-manage mobile tasks paused.";
                            pushStateToHud();
                            break;
                        case 7:
                            runAssistantCommand("auto summary");
                            break;
                        case 8:
                            runAutomationSelfTest();
                            break;
                        case 9:
                            showAndroidMcpDialog();
                            break;
                        case 10:
                            showPairPcDialog();
                            break;
                        case 11:
                            showNetworkScanDialog();
                            break;
                        case 12:
                            if (webView != null) {
                                webView.loadUrl("http://127.0.0.1:" + VictorLocalWebServer.PORT + "/memory_city.html");
                            }
                            break;
                    }
                })
                .show();
    }

    private void showAndroidMcpDialog() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(36, 22, 36, 12);

        TextView info = new TextView(this);
        info.setText("Local Mobile MCP Server: http://127.0.0.1:8080/mcp\n"
                + "Protocol: JSON-RPC 2.0 (2025-03-26) · 12 native phone-control tools.\n"
                + "Paste any portable {\"mcpServers\": {...}} JSON config below:");
        info.setTextSize(12f);
        info.setPadding(0, 0, 0, 10);
        layout.addView(info);

        EditText jsonInp = new EditText(this);
        jsonInp.setText(VictorMcpForegroundService.getSavedMcpConfig(this));
        jsonInp.setMinLines(6);
        jsonInp.setTextSize(11.5f);
        jsonInp.setGravity(Gravity.TOP | Gravity.START);
        layout.addView(jsonInp);

        new AlertDialog.Builder(this)
                .setTitle("MCP Servers & Plugins")
                .setView(layout)
                .setPositiveButton("Save Config", (d, w) -> {
                    String raw = jsonInp.getText().toString().trim();
                    try {
                        JSONObject parsed = new JSONObject(raw);
                        if (!parsed.has("mcpServers")) {
                            subtitle = "MCP config must include an 'mcpServers' object.";
                        } else {
                            VictorMcpForegroundService.saveMcpConfig(this, raw);
                            int count = parsed.getJSONObject("mcpServers").length();
                            subtitle = "Saved MCP config (" + count + " server(s)).";
                        }
                    } catch (Exception e) {
                        subtitle = "Invalid MCP JSON: " + e.getMessage();
                    }
                    pushStateToHud();
                })
                .setNeutralButton("Test Mobile MCP", (d, w) -> {
                    int toolCount = VictorMcpForegroundService.buildMcpToolsList().length();
                    subtitle = "Mobile MCP online at 127.0.0.1:8080/mcp (" + toolCount + " tools ready).";
                    pushStateToHud();
                })
                .setNegativeButton("Close", null)
                .show();
    }

    private void showApiKeyTestDialog() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(36, 22, 36, 12);

        SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
        String existingKey = prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, "").trim();
        if (existingKey.isEmpty()) {
            existingKey = prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, "").trim();
        }

        TextView lbl = new TextView(this);
        lbl.setText("Gemini API Key (instant voice & chat):");
        lbl.setPadding(0, 0, 0, 6);
        layout.addView(lbl);

        TextView demo = new TextView(this);
        demo.setText("Demo formats accepted:\n• AQ.ExampleKey_0123abcdEFGH-sample00000000 (AI Studio)\n• AIzaSyExampleKey1234567890abcdefghijkl (Classic)");
        demo.setTextSize(11f);
        demo.setTextColor(Color.parseColor("#94A3B8"));
        demo.setPadding(0, 0, 0, 10);
        layout.addView(demo);

        EditText keyInp = new EditText(this);
        keyInp.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        keyInp.setTransformationMethod(android.text.method.PasswordTransformationMethod.getInstance());
        keyInp.setHint("Paste AQ.Example... or AIzaSyExample... key");
        keyInp.setSingleLine(true);
        keyInp.setText(existingKey);
        layout.addView(keyInp);

        LinearLayout helperRow = new LinearLayout(this);
        helperRow.setOrientation(LinearLayout.HORIZONTAL);
        helperRow.setPadding(0, 10, 0, 10);

        Button pasteBtn = new Button(this);
        pasteBtn.setText("Paste");
        pasteBtn.setAllCaps(false);
        pasteBtn.setOnClickListener(v -> {
            ClipboardManager cb = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cb != null && cb.hasPrimaryClip() && cb.getPrimaryClip() != null && cb.getPrimaryClip().getItemCount() > 0) {
                CharSequence clip = cb.getPrimaryClip().getItemAt(0).coerceToText(this);
                if (clip != null) {
                    keyInp.setText(VictorAssistantCore.sanitizeApiKey(clip.toString()));
                }
            }
        });
        helperRow.addView(pasteBtn);

        final boolean[] visible = new boolean[]{false};
        Button showBtn = new Button(this);
        showBtn.setText("Show");
        showBtn.setAllCaps(false);
        showBtn.setOnClickListener(v -> {
            visible[0] = !visible[0];
            keyInp.setInputType(visible[0]
                    ? (InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD)
                    : (InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD));
            keyInp.setTransformationMethod(visible[0]
                    ? null
                    : android.text.method.PasswordTransformationMethod.getInstance());
            keyInp.setSelection(keyInp.getText().length());
            showBtn.setText(visible[0] ? "Hide" : "Show");
        });
        helperRow.addView(showBtn);
        layout.addView(helperRow);

        TextView resultTxt = new TextView(this);
        resultTxt.setText(existingKey.isEmpty() ? "Status: Not tested yet." : "Status: Key saved — tap Test Key to verify.");
        resultTxt.setTextSize(12.5f);
        resultTxt.setPadding(0, 6, 0, 4);
        layout.addView(resultTxt);

        final String previousKey = existingKey;
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("API Key & Test")
                .setView(layout)
                .setPositiveButton("Save Key", (d, w) -> {
                    String savedKey = VictorAssistantCore.sanitizeApiKey(keyInp.getText().toString());
                    SharedPreferences.Editor ed = prefs.edit()
                            .putString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini")
                            .putString(VictorAssistantCore.KEY_AI_MODEL, "")
                            .putString(VictorAssistantCore.KEY_AI_ENDPOINT, "")
                            .putString(VictorAssistantCore.KEY_AI_API_KEY, savedKey)
                            .putString(VictorAssistantCore.KEY_GEMINI_API_KEY, savedKey);
                    if (!savedKey.equals(previousKey)) {
                        ed.putString(VictorAssistantCore.KEY_DISCOVERED_GEMINI_MODEL, "");
                        VictorAssistantCore.resetGeminiModelCache();
                    }
                    ed.apply();
                    subtitle = savedKey.isEmpty() ? "API key cleared." : "API key saved — VICTOR voice & chat ready.";
                    pushStateToHud();
                })
                .setNeutralButton("Test Key", null)
                .setNegativeButton("Cancel", null)
                .create();

        dialog.setOnShowListener(di -> {
            Button testBtn = dialog.getButton(AlertDialog.BUTTON_NEUTRAL);
            testBtn.setOnClickListener(v -> {
                String keyToTest = VictorAssistantCore.sanitizeApiKey(keyInp.getText().toString());
                if (!keyToTest.equals(previousKey)) {
                    VictorAssistantCore.resetGeminiModelCache();
                }
                resultTxt.setTextColor(Color.parseColor("#38BDF8"));
                resultTxt.setText("Testing API key across active Gemini models…");
                testBtn.setEnabled(false);
                new Thread(() -> {
                    VictorLiveSession.resetCooldowns();
                    String out = VictorAssistantCore.testGeminiApiKey(MainActivity.this, keyToTest);
                    boolean ok = out.startsWith("OK:");
                    String liveOut = ok ? ("\n" + VictorLiveSession.testLiveEndpoint(keyToTest)) : "";
                    uiHandler.post(() -> {
                        testBtn.setEnabled(true);
                        resultTxt.setTextColor(Color.parseColor(ok ? "#10B981" : "#EF4444"));
                        resultTxt.setText(out + liveOut);
                        if (ok) {
                            offlineMode = false;
                            consecutiveVoiceErrors = 0;
                            prefs.edit()
                                    .putString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini")
                                    .putString(VictorAssistantCore.KEY_AI_MODEL, "")
                                    .putString(VictorAssistantCore.KEY_AI_ENDPOINT, "")
                                    .putString(VictorAssistantCore.KEY_AI_API_KEY, keyToTest)
                                    .putString(VictorAssistantCore.KEY_GEMINI_API_KEY, keyToTest)
                                    .apply();
                            subtitle = "API key verified (" + (liveOut.contains("OK") ? "REST + Live WS" : "REST ready") + ").";
                            pushStateToHud();
                        }
                    });
                }, "victor-api-key-test").start();
            });
        });
        dialog.show();
    }

    private void showNetworkScanDialog() {
        EditText inp = new EditText(this);
        inp.setHint("Host/IP or https://target (e.g. 127.0.0.1)");
        inp.setText("127.0.0.1");
        new AlertDialog.Builder(this)
                .setTitle("Run Real TCP / HTTP Security Scan")
                .setView(inp)
                .setPositiveButton("Scan Now", (d, w) -> runAssistantCommand("scan " + inp.getText().toString().trim()))
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void showPairPcDialog() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(36, 20, 36, 10);

        SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
        EditText urlInp = new EditText(this);
        urlInp.setHint("PC Link URL (e.g. http://192.168.1.10:8775)");
        urlInp.setText(prefs.getString(VictorPcLinkClient.KEY_PC_LINK_URL, "http://192.168.1.10:8775"));
        layout.addView(urlInp);

        EditText codeInp = new EditText(this);
        codeInp.setInputType(InputType.TYPE_CLASS_NUMBER);
        codeInp.setHint("6-Digit Security Code from PC ('victor --pair')");
        layout.addView(codeInp);

        EditText emailInp = new EditText(this);
        emailInp.setHint("Optional Google / Operator Email");
        emailInp.setText(prefs.getString(VictorPcLinkClient.KEY_ACCOUNT_EMAIL, ""));
        layout.addView(emailInp);

        new AlertDialog.Builder(this)
                .setTitle("Pair Mobile <-> PC VICTOR (" + VictorPcLinkClient.getPairedLabel(this) + ")")
                .setView(layout)
                .setPositiveButton("Pair Now", (d, w) -> {
                    String pcUrl = urlInp.getText().toString().trim();
                    String code = codeInp.getText().toString().trim();
                    String em = emailInp.getText().toString().trim();
                    subtitle = "Pairing with PC VICTOR...";
                    pushStateToHud();
                    new Thread(() -> {
                        String res = VictorPcLinkClient.pairWithPc(this, pcUrl, code, em);
                        subtitle = res;
                        pushStateToHud();
                        uiHandler.post(() -> speakVictorDsp(res));
                    }).start();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void requestAssistantRole() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            try {
                RoleManager rm = getSystemService(RoleManager.class);
                if (rm != null && rm.isRoleAvailable(RoleManager.ROLE_ASSISTANT) && !rm.isRoleHeld(RoleManager.ROLE_ASSISTANT)) {
                    startActivityForResult(rm.createRequestRoleIntent(RoleManager.ROLE_ASSISTANT), REQ_ROLE);
                    return;
                }
            } catch (Exception ignored) {
            }
        }
        VictorAssistantCore.openSettingsSafe(this,
                new Intent(Settings.ACTION_VOICE_INPUT_SETTINGS),
                new Intent(Settings.ACTION_MANAGE_DEFAULT_APPS_SETTINGS));
    }

    private void requestAllRuntimePermissions() {
        ArrayList<String> perms = new ArrayList<>();
        perms.add(Manifest.permission.RECORD_AUDIO);
        perms.add(Manifest.permission.CAMERA);
        perms.add(Manifest.permission.CALL_PHONE);
        perms.add(Manifest.permission.READ_CONTACTS);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            perms.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            perms.add(Manifest.permission.BLUETOOTH_CONNECT);
        }
        requestPermissions(perms.toArray(new String[0]), REQ_PERMS);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_MIC_AUTO_LISTEN && grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            startVoiceCapture();
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleLaunchIntent(intent);
    }

    private void handleLaunchIntent(Intent intent) {
        if (intent == null) {
            return;
        }
        String mode = intent.getStringExtra("window_mode");
        if (mode != null && !mode.trim().isEmpty()) {
            setViewMode(mode);
        }
        if (intent.getBooleanExtra("auto_listen", false)
                || Intent.ACTION_ASSIST.equals(intent.getAction())
                || Intent.ACTION_VOICE_COMMAND.equals(intent.getAction())) {
            uiHandler.postDelayed(this::startVoiceCapture, 300);
        }
    }

    @Override
    public void onBackPressed() {
        if ("orb_window".equals(windowMode)) {
            setViewMode("compact");
            return;
        }
        if (webView != null && webView.getUrl() != null && webView.getUrl().contains("memory_city.html")) {
            webView.loadUrl("http://127.0.0.1:" + VictorLocalWebServer.PORT + "/index.html");
            return;
        }
        moveTaskToBack(true);
    }

    @Override
    protected void onPause() {
        super.onPause();
        final boolean shouldHandOff = handsFreeMode && !userStoppedVoice && !offlineMode && !muted
                && VictorOverlayService.isRunning()
                && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        micHandoffExecutor.execute(() -> {
            if (voiceEngine != null && voiceEngine.isListening()) {
                voiceEngine.cancelListening();
            }
            if (liveSession != null && liveSession.isActive()) {
                liveSession.stop("Handed off to background orb.");
            }
            if (shouldHandOff) {
                try { Thread.sleep(180L); } catch (InterruptedException ignored) {}
                VictorOverlayService.startBackgroundVoice(this);
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        userStoppedVoice = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                .getBoolean(VictorAssistantCore.KEY_USER_STOPPED_VOICE, false);
        micHandoffExecutor.execute(() -> {
            boolean bgWasActive = VictorOverlayService.isBackgroundVoiceActive();
            if (bgWasActive) {
                VictorOverlayService.stopBackgroundVoice();
                try { Thread.sleep(180L); } catch (InterruptedException ignored) {}
            }
            if ((bgWasActive || (handsFreeMode && !userStoppedVoice))
                    && !offlineMode && !muted && !isFinishing()
                    && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                    && voiceEngine != null && voiceEngine.hasAudioTranscriptionProvider()) {
                uiHandler.post(() -> {
                    if ((liveSession == null || !liveSession.isActive())
                            && (voiceEngine == null || !voiceEngine.isListening())) {
                        startVoiceCapture();
                    }
                });
            }
        });
    }

    @Override
    protected void onDestroy() {
        micHandoffExecutor.shutdownNow();
        if (liveSession != null) {
            liveSession.stop("Activity closed.");
        }
        if (voiceEngine != null) {
            voiceEngine.release();
        }
        if (tts != null) {
            tts.shutdown();
        }
        if (webServer != null) {
            webServer.stop();
        }
        super.onDestroy();
    }

    private final class AndroidBridge {
        @JavascriptInterface
        public String getState() {
            return buildStateJson();
        }

        @JavascriptInterface
        public void sendText(String text) {
            runAssistantCommand(text);
        }

        @JavascriptInterface
        public void startVoiceCapture() {
            uiHandler.post(MainActivity.this::startVoiceCapture);
        }

        @JavascriptInterface
        public void toggleHandsFree() {
            uiHandler.post(MainActivity.this::toggleHandsFreeMode);
        }

        @JavascriptInterface
        public void toggleFloatingOrb() {
            uiHandler.post(MainActivity.this::toggleFloatingOrb);
        }

        @JavascriptInterface
        public void setOrbLocked(boolean locked) {
            VictorOverlayService.setOrbLocked(MainActivity.this, locked);
            updateQuickButtons();
            subtitle = locked ? "Top-middle orb locked." : "Top-middle orb unlocked.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void centerOrb() {
            VictorOverlayService.centerOrb();
            subtitle = "Orb centered at top-middle.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void setAutoManage(boolean enabled) {
            VictorMobileAutopilot.setEnabled(MainActivity.this, enabled);
            subtitle = enabled ? "Auto-manage mobile tasks active." : "Auto-manage mobile tasks paused.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void openSystemAccessAudit() {
            uiHandler.post(MainActivity.this::showSystemAccessDialog);
        }

        @JavascriptInterface
        public void toggleMute() {
            muted = !muted;
            if (liveSession != null) {
                liveSession.setMuted(muted);
            }
            if (muted) {
                stopAllSpeech();
            }
            subtitle = muted ? "Voice audio muted." : "Voice audio active.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void interrupt() {
            setUserStoppedVoice(true);
            if (liveSession != null) {
                liveSession.stop("Stopped.");
            }
            if (voiceEngine != null) {
                voiceEngine.cancelListening();
            }
            stopAllSpeech();
            status = "idle";
            subtitle = "Stopped.";
            updateQuickButtons();
            pushStateToHud();
        }

        @JavascriptInterface
        public void setWindowMode(String mode) {
            String clean = mode == null ? "compact" : mode.trim().toLowerCase(Locale.ROOT);
            if ("hidden".equals(clean) || "minimized".equals(clean)) {
                uiHandler.post(() -> moveTaskToBack(true));
            } else {
                setViewMode(clean);
            }
        }

        @JavascriptInterface
        public void setAlwaysOnTop(boolean enabled) {
            alwaysOnTop = enabled;
            uiHandler.post(() -> {
                if (enabled && !VictorOverlayService.isRunning()) {
                    toggleFloatingOrb();
                } else if (!enabled && VictorOverlayService.isRunning()) {
                    toggleFloatingOrb();
                }
            });
            pushStateToHud();
        }

        @JavascriptInterface
        public void setAutonomyMode(String mode) {
            String clean = mode == null ? "autopilot" : mode.trim().toLowerCase(Locale.ROOT);
            autonomyMode = clean;
            boolean enableAuto = !"observer".equals(clean);
            VictorMobileAutopilot.setEnabled(MainActivity.this, enableAuto);
            subtitle = "Autonomy mode: " + clean.toUpperCase(Locale.ROOT);
            pushStateToHud();
        }

        @JavascriptInterface
        public void runVictorBriefing() {
            runAssistantCommand("auto summary");
        }

        @JavascriptInterface
        public void saveApiKey(String keyName, String value) {
            String v = VictorAssistantCore.sanitizeApiKey(value);
            if ("GEMINI_API_KEY".equalsIgnoreCase(keyName) && !v.isEmpty()) {
                SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
                prefs.edit()
                        .putString(VictorAssistantCore.KEY_GEMINI_API_KEY, v)
                        .putString(VictorAssistantCore.KEY_AI_API_KEY, v)
                        .putString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini")
                        .putString(VictorAssistantCore.KEY_AI_MODEL, "")
                        .putString(VictorAssistantCore.KEY_DISCOVERED_GEMINI_MODEL, "")
                        .apply();
                VictorAssistantCore.resetGeminiModelCache();
                subtitle = "Gemini API key saved securely on device.";
                pushStateToHud();
            }
        }

        @JavascriptInterface
        public void setVoiceProfile(String profile) {
            applyVoicePersonaTts(profile);
            subtitle = "Voice persona switched to " + activeChar.replace("_", " ");
            pushStateToHud();
        }

        @JavascriptInterface
        public void calibrateMicrophone() {
            uiHandler.post(MainActivity.this::startVoiceCapture);
        }

        @JavascriptInterface
        public void openSetup() {
            uiHandler.post(MainActivity.this::showAndroidControlSheet);
        }

        @JavascriptInterface
        public void writeClipboard(String text) {
            ClipboardManager cb = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cb != null) {
                cb.setPrimaryClip(ClipData.newPlainText("VICTOR", text == null ? "" : text));
            }
        }

        @JavascriptInterface
        public String readClipboard() {
            ClipboardManager cb = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            if (cb != null && cb.hasPrimaryClip() && cb.getPrimaryClip() != null && cb.getPrimaryClip().getItemCount() > 0) {
                CharSequence c = cb.getPrimaryClip().getItemAt(0).coerceToText(MainActivity.this);
                return c != null ? c.toString() : "";
            }
            return "";
        }
    }
}
