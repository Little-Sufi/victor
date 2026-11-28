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
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.speech.RecognizerIntent;
import android.speech.tts.TextToSpeech;
import android.text.InputType;
import android.view.Gravity;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Locale;

/**
 * Full-Screen WebGL Neural Orb HUD Activity + Android System Assistant Bridge.
 */
public class MainActivity extends Activity {
    private static final int REQ_VOICE = 1001;
    private static final int REQ_PERMS = 1002;
    private static final int REQ_ROLE = 1003;

    private VictorLocalWebServer webServer;
    private WebView webView;
    private TextToSpeech tts;
    private final Handler uiHandler = new Handler(Looper.getMainLooper());

    private volatile boolean muted = false;
    private volatile String status = "idle";
    private volatile String subtitle = "VICTOR Android Online — Ready when you are.";
    private volatile String activeVoice = "Charon";
    private volatile String activeChar = "optimus_prime";
    private volatile String windowMode = "maximized";
    private volatile boolean overlayRunning = false;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        webServer = new VictorLocalWebServer(this);
        webServer.start();
        startForegroundService(new Intent(this, VictorMcpForegroundService.class));

        tts = new TextToSpeech(this, st -> {
            if (st == TextToSpeech.SUCCESS) {
                tts.setLanguage(Locale.US);
                applyVoicePersonaTts(activeChar);
            }
        });

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);

        webView = new WebView(this);
        WebSettings ws = webView.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(true);
        ws.setMediaPlaybackRequiresUserGesture(false);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);

        webView.setBackgroundColor(Color.TRANSPARENT);
        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                request.grant(request.getResources());
            }
        });
        webView.addJavascriptInterface(new AndroidBridge(), "VictorAndroid");
        webView.loadUrl("http://127.0.0.1:" + VictorLocalWebServer.PORT + "/index.html");
        root.addView(webView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        // Compact floating action pill bar at TOP-END so bottom command dock stays 100% clear
        LinearLayout quickBar = new LinearLayout(this);
        quickBar.setOrientation(LinearLayout.HORIZONTAL);
        quickBar.setGravity(Gravity.CENTER_VERTICAL);
        quickBar.setPadding(8, 6, 8, 6);
        quickBar.setBackgroundColor(Color.parseColor("#B804121C"));

        Button micBtn = makeQuickBtn("MIC", "#10B981");
        micBtn.setOnClickListener(v -> startVoiceCapture());
        quickBar.addView(micBtn);

        Button orbBtn = makeQuickBtn("ORB", "#0891B2");
        orbBtn.setOnClickListener(v -> toggleFloatingOrb());
        quickBar.addView(orbBtn);

        Button setupBtn = makeQuickBtn("SETUP", "#164E63");
        setupBtn.setOnClickListener(v -> showAndroidControlSheet());
        quickBar.addView(setupBtn);

        FrameLayout.LayoutParams barLp = new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT);
        barLp.gravity = Gravity.TOP | Gravity.END;
        barLp.setMargins(12, 12, 12, 12);
        root.addView(quickBar, barLp);

        setContentView(root);
        handleLaunchIntent(getIntent());
        scheduleTelemetryPush();
        startPcSyncLoop();
    }

    private Button makeQuickBtn(String label, String hexBg) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextSize(11f);
        b.setTextColor(Color.WHITE);
        b.setBackgroundColor(Color.parseColor(hexBg));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMarginEnd(10);
        b.setLayoutParams(lp);
        return b;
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
            state.put("provider", VictorPcLinkClient.isPaired(this) ? ("pc+" + aiProv) : aiProv);
            state.put("status", status);
            state.put("subtitle", subtitle);
            state.put("muted", muted);
            state.put("hibernating", false);
            state.put("link", VictorPcLinkClient.isPaired(this) ? "ONLINE · PC PAIRED" : "ONLINE");
            state.put("window_mode", windowMode);
            state.put("active_character", activeChar);
            state.put("voice", activeVoice);
            state.put("spoken_language", "en");
            state.put("cpu_percent", tel.optInt("cpu_percent", 0));
            state.put("ram_percent", tel.optInt("ram_percent", 0));
            state.put("ram_used", tel.optString("ram_used", "2.0 GB"));
            state.put("ram_total", tel.optString("ram_total", "8.0 GB"));
            state.put("disk_percent", tel.optInt("disk_percent", 40));
            state.put("disk_free", tel.optString("disk_free", "32 GB free"));
            state.put("battery", tel.optInt("battery_percent", 100) + "%");
            state.put("load_avg", "Android " + tel.optString("android_version", "14"));
            state.put("mcp_tools", 32);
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

    private void speakRobotic(String text) {
        if (tts == null || muted || text == null || text.trim().isEmpty()) {
            return;
        }
        String clean = text
                .replaceAll("```[\\s\\S]*?```", " Code block generated. ")
                .replaceAll("[#*`_>~]", " ")
                .replaceAll("\\s+", " ")
                .trim();
        if (clean.length() > 900) {
            clean = clean.substring(0, 900);
        }
        String[] chunks = clean.split("(?<=[.!?])\\s+");
        for (int i = 0; i < chunks.length; i++) {
            String part = chunks[i].trim();
            if (!part.isEmpty()) {
                tts.speak(part, i == 0 ? TextToSpeech.QUEUE_FLUSH : TextToSpeech.QUEUE_ADD, null, "victor_reply_" + i);
            }
        }
    }

    private void runAssistantCommand(String text) {
        if (text == null || text.trim().isEmpty()) {
            return;
        }
        status = "thinking";
        subtitle = "Executing: " + text;
        pushStateToHud();

        new Thread(() -> {
            String result = VictorAssistantCore.executeNaturalCommand(this, text);
            status = "speaking";
            subtitle = result;
            pushStateToHud();

            uiHandler.post(() -> speakRobotic(result));
            uiHandler.postDelayed(() -> {
                status = "idle";
                pushStateToHud();
            }, 2200);
        }).start();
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
                                subtitle = "[PC -> Phone] " + say;
                                pushStateToHud();
                                uiHandler.post(() -> speakRobotic(say));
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
        if (tts == null) {
            return;
        }
        try {
            if (tts.getVoices() != null) {
                for (android.speech.tts.Voice v : tts.getVoices()) {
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
        if ("optimus_prime".equals(persona) || "megatron".equals(persona)) {
            tts.setPitch(0.62f);
            tts.setSpeechRate(0.92f);
        } else if ("ultron".equals(persona)) {
            tts.setPitch(0.76f);
            tts.setSpeechRate(0.96f);
        } else {
            tts.setPitch(0.90f);
            tts.setSpeechRate(1.0f);
        }
    }

    private void startVoiceCapture() {
        status = "listening";
        subtitle = "Listening via Android SpeechRecognizer...";
        pushStateToHud();
        try {
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_PROMPT, "VICTOR Listening...");
            startActivityForResult(intent, REQ_VOICE);
        } catch (Exception e) {
            status = "idle";
            subtitle = "Voice recognizer unavailable: " + e.getMessage();
            pushStateToHud();
        }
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
        lbl.setText("Active AI Engine:");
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
                    prefs.edit()
                            .putString(VictorAssistantCore.KEY_AI_PROVIDER, sel)
                            .putString(VictorAssistantCore.KEY_AI_MODEL, modelInp.getText().toString().trim())
                            .putString(VictorAssistantCore.KEY_AI_ENDPOINT, epInp.getText().toString().trim())
                            .putString(VictorAssistantCore.KEY_AI_API_KEY, keyInp.getText().toString().trim())
                            .apply();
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
                        uiHandler.post(() -> speakRobotic(res));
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

    private void promptPreference(String title, String hint, String prefKey, boolean secret) {
        EditText input = new EditText(this);
        if (secret) {
            input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        }
        input.setHint(hint);
        new AlertDialog.Builder(this)
                .setTitle(title)
                .setView(input)
                .setPositiveButton("Save", (d, w) -> {
                    SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
                    prefs.edit().putString(prefKey, input.getText().toString().trim()).apply();
                    subtitle = title + " saved cleanly.";
                    pushStateToHud();
                })
                .setNegativeButton("Cancel", null)
                .show();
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
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_VOICE && resultCode == RESULT_OK && data != null) {
            ArrayList<String> matches = data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if (matches != null && !matches.isEmpty()) {
                runAssistantCommand(matches.get(0));
            }
        } else if (requestCode == REQ_VOICE) {
            status = "idle";
            pushStateToHud();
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
        public void toggleMute() {
            muted = !muted;
            subtitle = muted ? "Voice audio muted." : "Voice audio active.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void interrupt() {
            if (tts != null) {
                tts.stop();
            }
            status = "idle";
            subtitle = "Speech stopped.";
            pushStateToHud();
        }

        @JavascriptInterface
        public void setWindowMode(String mode) {
            String clean = mode == null ? "compact" : mode.trim().toLowerCase(Locale.ROOT);
            if ("hidden".equals(clean) || "minimized".equals(clean)) {
                uiHandler.post(() -> moveTaskToBack(true));
            } else if ("compact".equals(clean)) {
                uiHandler.post(() -> toggleFloatingOrb());
            } else {
                windowMode = clean;
                pushStateToHud();
            }
        }

        @JavascriptInterface
        public void setVoiceProfile(String profile) {
            activeChar = profile == null ? "optimus_prime" : profile.trim().toLowerCase(Locale.ROOT);
            applyVoicePersonaTts(activeChar);
            subtitle = "Voice persona switched to " + activeChar.replace("_", " ");
            pushStateToHud();
        }

        @JavascriptInterface
        public void calibrateMicrophone() {
            uiHandler.post(() -> startVoiceCapture());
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
