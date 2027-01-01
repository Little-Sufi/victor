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
import android.provider.Settings;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.speech.tts.Voice;
import android.text.InputType;
import android.view.Gravity;
import android.view.ViewGroup;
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
 * Full-Screen WebView Aurora Orb HUD Activity + Dedicated In-App VICTOR Voice Engine.
 * Never invokes Google's native voice search popup dialog.
 */
public class MainActivity extends Activity implements VictorVoiceEngine.Listener {
    private static final int REQ_PERMS = 1002;
    private static final int REQ_ROLE = 1003;
    private static final int REQ_MIC_AUTO_LISTEN = 1004;

    private VictorLocalWebServer webServer;
    private VictorVoiceEngine voiceEngine;
    private WebView webView;
    private TextToSpeech tts;
    private Button micBtn;
    private Button hfBtn;
    private final Handler uiHandler = new Handler(Looper.getMainLooper());
    private final AtomicInteger utteranceSeq = new AtomicInteger(0);

    private volatile boolean muted = false;
    private volatile boolean handsFreeMode = false;
    private volatile String status = "idle";
    private volatile String subtitle = "VICTOR Android Online — tap MIC for in-app voice.";
    private volatile String activeVoice = "Charon";
    private volatile String activeChar = "optimus_prime";
    private volatile String windowMode = "compact";
    private volatile String autonomyMode = "autopilot";
    private volatile boolean alwaysOnTop = true;
    private volatile boolean overlayRunning = false;
    private volatile float inputLevel = 0f;
    private volatile float outputLevel = 0f;
    private long lastLevelPushMs = 0L;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        webServer = new VictorLocalWebServer(this);
        webServer.start();
        startForegroundService(new Intent(this, VictorMcpForegroundService.class));

        voiceEngine = new VictorVoiceEngine(this, this);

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

        // Compact native quick bar stacked ABOVE WebView so nothing overlaps HUD buttons.
        LinearLayout quickBar = new LinearLayout(this);
        quickBar.setOrientation(LinearLayout.HORIZONTAL);
        quickBar.setGravity(Gravity.CENTER_VERTICAL | Gravity.END);
        quickBar.setPadding(16, 10, 16, 10);
        quickBar.setBackgroundColor(Color.parseColor("#08131E"));

        TextView badge = new TextView(this);
        badge.setText("VICTOR VOICE");
        badge.setTextSize(11f);
        badge.setTextColor(Color.parseColor("#7DD3FC"));
        LinearLayout.LayoutParams badgeLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        badge.setLayoutParams(badgeLp);
        quickBar.addView(badge);

        micBtn = makeQuickBtn("MIC", "#10B981");
        micBtn.setOnClickListener(v -> startVoiceCapture());
        quickBar.addView(micBtn);

        hfBtn = makeQuickBtn("HF OFF", "#334155");
        hfBtn.setOnClickListener(v -> toggleHandsFreeMode());
        quickBar.addView(hfBtn);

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
    }

    private Button makeQuickBtn(String label, String hexBg) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextSize(10.5f);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor(hexBg));
        b.setPadding(18, 6, 18, 6);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMarginStart(8);
        b.setLayoutParams(lp);
        return b;
    }

    private void updateQuickButtons() {
        uiHandler.post(() -> {
            if (micBtn != null) {
                if ("listening".equals(status)) {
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
        });
    }

    private void toggleHandsFreeMode() {
        handsFreeMode = !handsFreeMode;
        subtitle = handsFreeMode
                ? "Hands-free continuous voice ON — VICTOR will keep listening after replying."
                : "Hands-free mode OFF — tap MIC when you want to speak.";
        updateQuickButtons();
        pushStateToHud();
        if (handsFreeMode && !voiceEngine.isListening()) {
            startVoiceCapture();
        }
    }

    private void scheduleTelemetryPush() {
        uiHandler.postDelayed(new Runnable() {
            @Override
            public void run() {
                pushStateToHud();
                uiHandler.postDelayed(this, 1200);
            }
        }, 1200);
    }

    private String buildStateJson() {
        JSONObject state = new JSONObject();
        try {
            JSONObject tel = VictorAssistantCore.getTelemetry(this);
            SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
            String aiProv = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").toLowerCase(Locale.ROOT);
            String aiKey = prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, "").trim();
            String gemKey = prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, "").trim();
            boolean geminiSet = !gemKey.isEmpty() || ("gemini".equals(aiProv) && !aiKey.isEmpty());

            state.put("provider", VictorPcLinkClient.isPaired(this) ? ("pc+" + aiProv) : aiProv);
            state.put("status", status);
            state.put("subtitle", subtitle);
            state.put("muted", muted);
            state.put("hibernating", false);
            state.put("always_on_top", alwaysOnTop);
            state.put("link", VictorPcLinkClient.isPaired(this) ? "ONLINE · PC PAIRED" : "ONLINE");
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
            state.put("autopilot", new JSONObject().put("mode", autonomyMode));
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
        status = "thinking";
        subtitle = "🎤 You: " + transcript;
        pushStateToHud();
        runAssistantCommand(transcript);
    }

    @Override
    public void onError(String message) {
        status = "idle";
        subtitle = message;
        inputLevel = 0f;
        updateQuickButtons();
        pushStateToHud();
    }

    private void speakVictorDsp(String text) {
        if (tts == null || muted || text == null || text.trim().isEmpty()) {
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

        VictorAudioDsp.VoicePreset preset = VictorAudioDsp.resolvePreset(activeChar);
        String uttId = "victor_dsp_" + utteranceSeq.incrementAndGet();
        File wavFile = new File(getCacheDir(), uttId + ".wav");
        int res = tts.synthesizeToFile(clean, null, wavFile, uttId);
        if (res != TextToSpeech.SUCCESS) {
            // Fallback to direct in-app TextToSpeech stream without Google search UI.
            tts.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "victor_direct_" + uttId);
            uiHandler.postDelayed(this::handleTtsFallbackFinish, Math.max(1800, clean.length() * 55L));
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
            if (handsFreeMode && !muted && !isFinishing()) {
                uiHandler.postDelayed(() -> {
                    if (handsFreeMode && !voiceEngine.isListening() && !isFinishing()) {
                        startVoiceCapture();
                    }
                }, 420);
            }
        }
    }

    private boolean handleLocalUiVoiceCommand(String raw) {
        String lower = VictorAssistantCore.normalizeVoiceInput(raw).toLowerCase(Locale.ROOT);
        if (lower.equals("hands free on") || lower.equals("enable hands free") || lower.equals("continuous listening")) {
            if (!handsFreeMode) {
                handsFreeMode = true;
                updateQuickButtons();
            }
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
        if (lower.contains("floating orb") && (lower.contains("show") || lower.contains("on") || lower.contains("enable"))) {
            uiHandler.post(() -> {
                if (!overlayRunning) toggleFloatingOrb();
            });
            return true;
        }
        if (lower.contains("floating orb") && (lower.contains("hide") || lower.contains("off") || lower.contains("close"))) {
            uiHandler.post(() -> {
                if (overlayRunning) toggleFloatingOrb();
            });
            return true;
        }
        if (lower.equals("open big orb") || lower.equals("big orb")) {
            windowMode = "orb_window";
            pushStateToHud();
            announceLocal("Switched to Big Orb Studio.");
            return true;
        }
        if (lower.equals("open dashboard") || lower.equals("show dashboard")) {
            windowMode = "expanded_pill";
            pushStateToHud();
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
            subtitle = "Grant Microphone access for VICTOR's in-app voice assistant.";
            pushStateToHud();
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_MIC_AUTO_LISTEN);
            return;
        }
        if (voiceEngine == null) {
            return;
        }
        if (!voiceEngine.isListening() && !voiceEngine.hasAudioTranscriptionProvider()) {
            subtitle = "Configure a Gemini, Groq, or OpenAI key in SETUP for VICTOR in-app voice (no Google popup).";
            pushStateToHud();
            showAiProviderDialog();
            return;
        }
        voiceEngine.startListening();
    }

    private void toggleFloatingOrb() {
        if (!Settings.canDrawOverlays(this)) {
            startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                    Uri.parse("package:" + getPackageName())));
            subtitle = "Grant 'Display over other apps' permission, then tap ORB again.";
            pushStateToHud();
            return;
        }
        Intent svc = new Intent(this, VictorOverlayService.class);
        if (overlayRunning) {
            stopService(svc);
            overlayRunning = false;
            subtitle = "Floating Orb minimized cleanly.";
        } else {
            startForegroundService(svc);
            overlayRunning = true;
            subtitle = "Floating Orb active — minimizing main cockpit.";
            moveTaskToBack(true);
        }
        pushStateToHud();
    }

    private void showAndroidControlSheet() {
        String[] options = new String[]{
                "Configure AI Provider (Gemini / OpenRouter / Groq / OpenAI / Ollama LAN)",
                "Pair with PC VICTOR (6-Digit Security Code)",
                "Run Network Port / HTTP Security Scan",
                "Open Neural Architecture 3D Viewer",
                "Sync & Read PC Data Exchange Inbox",
                "Run Android Security Posture Audit",
                "Audit Installed User vs System Apps",
                "Set VICTOR as Default Digital Assistant",
                "Enable System UI Automation (Accessibility)",
                "Enable Notification Hub Listener",
                "Grant Do Not Disturb / Brightness Control Access",
                "Grant Phone / Contacts / Mic / Camera Permissions"
        };
        new AlertDialog.Builder(this)
                .setTitle("VICTOR Full Control & AI Setup")
                .setItems(options, (dialog, which) -> {
                    switch (which) {
                        case 0:
                            showAiProviderDialog();
                            break;
                        case 1:
                            showPairPcDialog();
                            break;
                        case 2:
                            showNetworkScanDialog();
                            break;
                        case 3:
                            if (webView != null) {
                                webView.loadUrl("http://127.0.0.1:" + VictorLocalWebServer.PORT + "/memory_city.html");
                            }
                            break;
                        case 4:
                            runAssistantCommand("pc inbox");
                            break;
                        case 5:
                            runAssistantCommand("security report");
                            break;
                        case 6:
                            runAssistantCommand("audit apps");
                            break;
                        case 7:
                            requestAssistantRole();
                            break;
                        case 8:
                            startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));
                            break;
                        case 9:
                            startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
                            break;
                        case 10:
                            startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS));
                            break;
                        case 11:
                            requestAllRuntimePermissions();
                            break;
                    }
                })
                .show();
    }

    private void showAiProviderDialog() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(36, 20, 36, 10);

        SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
        String[] providers = new String[]{"gemini", "openrouter", "groq", "openai", "ollama", "custom"};
        Spinner provSpinner = new Spinner(this);
        provSpinner.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, providers));
        String curProv = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini");
        for (int i = 0; i < providers.length; i++) {
            if (providers[i].equalsIgnoreCase(curProv)) {
                provSpinner.setSelection(i);
                break;
            }
        }
        TextView lbl = new TextView(this);
        lbl.setText("Active AI Engine (also powers in-app Voice):");
        layout.addView(lbl);
        layout.addView(provSpinner);

        EditText modelInp = new EditText(this);
        modelInp.setHint("Model (e.g. gemini-2.5-flash, openrouter/free, llama3.2)");
        modelInp.setText(prefs.getString(VictorAssistantCore.KEY_AI_MODEL, ""));
        layout.addView(modelInp);

        EditText epInp = new EditText(this);
        epInp.setHint("Endpoint URL (optional; e.g. http://192.168.1.10:11434)");
        epInp.setText(prefs.getString(VictorAssistantCore.KEY_AI_ENDPOINT, ""));
        layout.addView(epInp);

        EditText keyInp = new EditText(this);
        keyInp.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        keyInp.setHint("API Key (optional for local/LAN Ollama)");
        String existingKey = prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, "");
        if (existingKey.isEmpty()) existingKey = prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, "");
        keyInp.setText(existingKey);
        layout.addView(keyInp);

        new AlertDialog.Builder(this)
                .setTitle("Configure Standalone AI Provider")
                .setView(layout)
                .setPositiveButton("Save Engine", (d, w) -> {
                    String sel = String.valueOf(provSpinner.getSelectedItem());
                    String savedKey = keyInp.getText().toString().trim();
                    SharedPreferences.Editor ed = prefs.edit()
                            .putString(VictorAssistantCore.KEY_AI_PROVIDER, sel)
                            .putString(VictorAssistantCore.KEY_AI_MODEL, modelInp.getText().toString().trim())
                            .putString(VictorAssistantCore.KEY_AI_ENDPOINT, epInp.getText().toString().trim())
                            .putString(VictorAssistantCore.KEY_AI_API_KEY, savedKey);
                    if ("gemini".equalsIgnoreCase(sel)) {
                        ed.putString(VictorAssistantCore.KEY_GEMINI_API_KEY, savedKey);
                    }
                    ed.apply();
                    subtitle = "AI Provider updated: " + sel.toUpperCase(Locale.ROOT);
                    pushStateToHud();
                })
                .setNegativeButton("Cancel", null)
                .show();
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
            RoleManager rm = getSystemService(RoleManager.class);
            if (rm != null && rm.isRoleAvailable(RoleManager.ROLE_ASSISTANT) && !rm.isRoleHeld(RoleManager.ROLE_ASSISTANT)) {
                startActivityForResult(rm.createRequestRoleIntent(RoleManager.ROLE_ASSISTANT), REQ_ROLE);
                return;
            }
        }
        startActivity(new Intent(Settings.ACTION_VOICE_INPUT_SETTINGS));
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
        handleLaunchIntent(intent);
    }

    private void handleLaunchIntent(Intent intent) {
        if (intent != null && (intent.getBooleanExtra("auto_listen", false)
                || Intent.ACTION_ASSIST.equals(intent.getAction())
                || Intent.ACTION_VOICE_COMMAND.equals(intent.getAction()))) {
            uiHandler.postDelayed(this::startVoiceCapture, 300);
        }
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.getUrl() != null && webView.getUrl().contains("memory_city.html")) {
            webView.loadUrl("http://127.0.0.1:" + VictorLocalWebServer.PORT + "/index.html");
            return;
        }
        moveTaskToBack(true);
    }

    @Override
    protected void onDestroy() {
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
        public void toggleMute() {
            muted = !muted;
            if (muted) {
                stopAllSpeech();
            }
            subtitle = muted ? "Voice audio muted." : "Voice audio active.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void interrupt() {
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
            } else if ("compact".equals(clean)) {
                windowMode = "compact";
                pushStateToHud();
            } else {
                windowMode = clean;
                pushStateToHud();
            }
        }

        @JavascriptInterface
        public void setAlwaysOnTop(boolean enabled) {
            alwaysOnTop = enabled;
            uiHandler.post(() -> {
                if (enabled && !overlayRunning) {
                    toggleFloatingOrb();
                } else if (!enabled && overlayRunning) {
                    toggleFloatingOrb();
                }
            });
            pushStateToHud();
        }

        @JavascriptInterface
        public void setAutonomyMode(String mode) {
            String clean = mode == null ? "autopilot" : mode.trim().toLowerCase(Locale.ROOT);
            autonomyMode = clean;
            subtitle = "Autonomy mode: " + clean.toUpperCase(Locale.ROOT);
            pushStateToHud();
        }

        @JavascriptInterface
        public void runVictorBriefing() {
            runAssistantCommand("briefing");
        }

        @JavascriptInterface
        public void saveApiKey(String keyName, String value) {
            String v = value == null ? "" : value.trim();
            if ("GEMINI_API_KEY".equalsIgnoreCase(keyName) && !v.isEmpty()) {
                SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
                prefs.edit()
                        .putString(VictorAssistantCore.KEY_GEMINI_API_KEY, v)
                        .putString(VictorAssistantCore.KEY_AI_API_KEY, v)
                        .putString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini")
                        .apply();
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
