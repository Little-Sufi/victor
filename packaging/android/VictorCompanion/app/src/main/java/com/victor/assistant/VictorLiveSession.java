package com.victor.assistant;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.media.audiofx.AcousticEchoCanceler;
import android.media.audiofx.NoiseSuppressor;
import android.net.Uri;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Locale;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;

import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/**
 * Real-time full-duplex Gemini Live API client for VICTOR Android (zero external deps).
 *
 * Connects over a raw RFC 6455 TLS WebSocket to BidiGenerateContent using gemini-live-1
 * (fallback: gemini-4-live). Streams 16 kHz mono PCM16 upward in 40 ms frames while the
 * user speaks, receives 24 kHz native Charon/Fenrir PCM16 downward through a non-blocking
 * playback queue + click-free StreamingProcessor DSP, auto-reconnects seamlessly in
 * always-on mode, handles instant barge-in, and executes Android tool calls mid-conversation.
 */
public final class VictorLiveSession {
    public static final int INPUT_SAMPLE_RATE = 16000;
    public static final int OUTPUT_SAMPLE_RATE = 24000;
    // 40 ms chunks @ 16 kHz mono PCM16 = 640 samples = 1280 bytes (ultra-responsive live streaming).
    private static final int CHUNK_SAMPLES = 640;
    private static final int CHUNK_BYTES = CHUNK_SAMPLES * 2;
    private static final String WS_HOST = "generativelanguage.googleapis.com";
    private static final String WS_PATH_BASE =
            "/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent";
    private static final String[] LIVE_MODELS = new String[]{"gemini-live-1", "gemini-4-live"};
    private static final long IDLE_AUTO_CLOSE_MS = 120000L;
    private static final long SETUP_TIMEOUT_MS = 3500L;
    private static final SecureRandom RNG = new SecureRandom();

    public interface Callback {
        void onLiveState(String status, String subtitle);

        void onLiveInputLevel(float level);

        void onLiveOutputLevel(float level);

        void onLiveToolAction(String command, String result);

        void onLiveClosed(boolean fallbackRecommended, String reason);
    }

    private final Context appContext;
    private final Callback callback;
    private final AtomicBoolean active = new AtomicBoolean(false);
    private final AtomicBoolean setupDone = new AtomicBoolean(false);
    private final AtomicBoolean modelSpeaking = new AtomicBoolean(false);
    private final AtomicBoolean handsFree = new AtomicBoolean(false);
    private final AtomicBoolean turnFinishedOnce = new AtomicBoolean(false);
    private final AtomicLong lastActivityMs = new AtomicLong(0L);
    private final Object sendLock = new Object();

    private volatile SSLSocket socket;
    private volatile OutputStream wsOut;
    private volatile AudioRecord recorder;
    private volatile AudioTrack player;
    private volatile AcousticEchoCanceler aec;
    private volatile NoiseSuppressor ns;
    private volatile VictorAudioDsp.StreamingProcessor dspProcessor;
    private volatile float currentOutLevel = 0f;
    private volatile StringBuilder inputTranscriptBuf = new StringBuilder();
    private volatile StringBuilder outputTranscriptBuf = new StringBuilder();
    private volatile String activeVoiceName = "Charon";
    private volatile String activeDspEffect = "metallic_bass";
    private volatile String activeStyle = "";
    private volatile boolean muted = false;
    private volatile boolean fallbackTriggered = false;
    private volatile Thread sessionThread;
    private volatile Thread micThread;
    private volatile Thread playbackThread;
    private final LinkedBlockingQueue<byte[]> playQueue = new LinkedBlockingQueue<>(96);
    private volatile String lastInputTranscript = "";
    private final AtomicLong lastVoiceEnergyMs = new AtomicLong(0L);

    public VictorLiveSession(Context context, Callback callback) {
        this.appContext = context.getApplicationContext();
        this.callback = callback;
    }

    public boolean isActive() {
        return active.get();
    }

    public void setHandsFree(boolean enabled) {
        handsFree.set(enabled);
        lastActivityMs.set(System.currentTimeMillis());
    }

    public void setMuted(boolean isMuted) {
        muted = isMuted;
        if (isMuted) {
            flushAudioOutput();
        }
    }

    public boolean hasGeminiKey() {
        return !getGeminiKey().isEmpty();
    }

    private String getGeminiKey() {
        SharedPreferences prefs = appContext.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = VictorAssistantCore.sanitizeApiKey(prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, ""));
        String geminiKey = VictorAssistantCore.sanitizeApiKey(prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, ""));
        if ("gemini".equals(provider) && !apiKey.isEmpty()) {
            return apiKey;
        }
        return geminiKey;
    }

    public boolean start(VictorAudioDsp.VoicePreset preset, boolean continuousHandsFree) {
        String apiKey = getGeminiKey();
        if (apiKey.isEmpty()) {
            return false;
        }
        if (active.get()) {
            handsFree.set(continuousHandsFree);
            lastActivityMs.set(System.currentTimeMillis());
            return true;
        }
        if (preset != null) {
            activeVoiceName = preset.providerVoice != null ? preset.providerVoice : "Charon";
            activeDspEffect = preset.dspEffect != null ? preset.dspEffect : "metallic_bass";
            activeStyle = preset.styleDirection != null ? preset.styleDirection : "";
        }
        handsFree.set(continuousHandsFree);
        active.set(true);
        setupDone.set(false);
        modelSpeaking.set(false);
        turnFinishedOnce.set(false);
        fallbackTriggered = false;
        inputTranscriptBuf = new StringBuilder();
        outputTranscriptBuf = new StringBuilder();
        lastActivityMs.set(System.currentTimeMillis());

        if (callback != null) {
            callback.onLiveState("listening", "Connecting real-time VICTOR Live…");
        }

        sessionThread = new Thread(() -> runSession(apiKey), "victor-live-ws");
        sessionThread.setDaemon(true);
        sessionThread.start();
        return true;
    }

    public void stop(String reason) {
        boolean wasActive = active.getAndSet(false);
        setupDone.set(false);
        modelSpeaking.set(false);
        releaseAudio();
        closeSocketGracefully(1000, reason == null ? "client_stop" : reason);
        if (callback != null) {
            callback.onLiveInputLevel(0f);
            callback.onLiveOutputLevel(0f);
            if (wasActive && !fallbackTriggered) {
                callback.onLiveClosed(false, reason == null ? "Stopped." : reason);
            }
        }
    }

    public void sendText(String text) {
        if (!active.get() || !setupDone.get() || text == null || text.trim().isEmpty()) {
            return;
        }
        try {
            JSONObject msg = new JSONObject().put("realtimeInput",
                    new JSONObject().put("text", text.trim()));
            sendWsText(msg.toString());
            lastActivityMs.set(System.currentTimeMillis());
        } catch (Exception ignored) {
        }
    }

    private void runSession(String apiKey) {
        String lastFail = "Live connection unavailable.";
        int reconnectAttempts = 0;
        final int maxReconnects = 4;

        try {
            while (active.get()) {
                boolean completedTurnThisConnect = false;
                for (String model : LIVE_MODELS) {
                    if (!active.get()) {
                        return;
                    }
                    if (VictorAssistantCore.isModelTemporarilyOverloaded(model)) {
                        continue;
                    }
                    boolean connected = false;
                    try {
                        openWebSocketAndHandshake(apiKey);
                        connected = true;
                        setupDone.set(false);
                        turnFinishedOnce.set(false);
                        sendSetupMessage(model);
                        BufferedInputStream bis = new BufferedInputStream(socket.getInputStream(), 16384);

                        long setupDeadline = System.currentTimeMillis() + SETUP_TIMEOUT_MS;
                        boolean ok = readFramesLoop(bis, setupDeadline);
                        completedTurnThisConnect = ok || turnFinishedOnce.get();
                        if (!active.get()) {
                            return;
                        }
                        if (completedTurnThisConnect) {
                            reconnectAttempts = 0;
                            break;
                        }
                        lastFail = "Live setup did not complete on " + model + ".";
                    } catch (java.net.SocketTimeoutException ste) {
                        if (!active.get()) {
                            return;
                        }
                        if (handsFree.get()) {
                            // Keep alive in always-on mode — reconnect silently rather than killing the mic.
                            completedTurnThisConnect = true;
                            reconnectAttempts = 0;
                            break;
                        }
                        lastFail = VictorAssistantCore.formatNetworkError(ste);
                    } catch (Exception e) {
                        lastFail = VictorAssistantCore.formatNetworkError(e);
                        if (connected && !turnFinishedOnce.get()) {
                            VictorAssistantCore.markGeminiModelOverloaded(model);
                        }
                        if (turnFinishedOnce.get() && handsFree.get()) {
                            completedTurnThisConnect = true;
                            break;
                        }
                    } finally {
                        releaseMic();
                        releasePlayer();
                        closeSocketQuietly();
                    }
                }

                if (!active.get()) {
                    return;
                }
                if (handsFree.get() && (completedTurnThisConnect || reconnectAttempts < maxReconnects)) {
                    if (!completedTurnThisConnect) {
                        reconnectAttempts++;
                    }
                    long backoffMs = Math.min(1500L, 250L * (reconnectAttempts + 1));
                    try {
                        Thread.sleep(backoffMs);
                    } catch (InterruptedException ignored) {
                        return;
                    }
                    continue;
                }
                break;
            }
        } finally {
            releaseAudio();
            closeSocketQuietly();
            if (active.getAndSet(false)) {
                setupDone.set(false);
                modelSpeaking.set(false);
                fallbackTriggered = true;
                if (callback != null) {
                    callback.onLiveClosed(true, lastFail);
                }
            }
        }
    }

    private void openWebSocketAndHandshake(String apiKey) throws IOException {
        SSLSocketFactory sf = (SSLSocketFactory) SSLSocketFactory.getDefault();
        SSLSocket ssl = (SSLSocket) sf.createSocket();
        ssl.connect(new InetSocketAddress(WS_HOST, 443), 5000);
        ssl.setTcpNoDelay(true);
        ssl.setSoTimeout(30000);
        ssl.startHandshake();

        byte[] keyBytes = new byte[16];
        RNG.nextBytes(keyBytes);
        String wsKey = Base64.encodeToString(keyBytes, Base64.NO_WRAP);
        String path = WS_PATH_BASE + "?key=" + Uri.encode(apiKey);

        String req = "GET " + path + " HTTP/1.1\r\n"
                + "Host: " + WS_HOST + "\r\n"
                + "Upgrade: websocket\r\n"
                + "Connection: Upgrade\r\n"
                + "Sec-WebSocket-Key: " + wsKey + "\r\n"
                + "Sec-WebSocket-Version: 13\r\n"
                + "Origin: https://" + WS_HOST + "\r\n"
                + "\r\n";

        OutputStream out = ssl.getOutputStream();
        out.write(req.getBytes(StandardCharsets.US_ASCII));
        out.flush();

        // Read HTTP headers byte-by-byte so we never consume initial WebSocket frame bytes.
        InputStream in = ssl.getInputStream();
        ByteArrayOutputStream hdr = new ByteArrayOutputStream(512);
        int state = 0;
        while (state < 4) {
            int b = in.read();
            if (b == -1) {
                ssl.close();
                throw new EOFException("Live WebSocket closed during handshake.");
            }
            hdr.write(b);
            if ((state == 0 || state == 2) && b == '\r') {
                state++;
            } else if ((state == 1 || state == 3) && b == '\n') {
                state++;
            } else {
                state = (b == '\r') ? 1 : 0;
            }
            if (hdr.size() > 8192) {
                ssl.close();
                throw new IOException("Handshake header too large.");
            }
        }
        String hdrText = hdr.toString("US-ASCII");
        if (!hdrText.startsWith("HTTP/1.1 101") && !hdrText.startsWith("HTTP/1.0 101")) {
            ssl.close();
            String firstLine = hdrText.split("\r\n")[0];
            throw new IOException("Live WS rejected: " + firstLine);
        }
        this.socket = ssl;
        this.wsOut = out;
    }

    private void sendSetupMessage(String model) throws Exception {
        String tel = VictorAssistantCore.getTelemetry(appContext).toString();
        String systemText = "You are VICTOR, a real-time robotic autonomous AI Assistant running natively on Android. "
                + "Address the user concisely as Sir. Respond briskly in 1 short sentence. "
                + (activeStyle.isEmpty() ? "" : ("Vocal direction: " + activeStyle + ". "))
                + "STRICT SELECTIVE LISTENING: You are listening continuously. ONLY respond or call a tool when you clearly hear: (1) 'Hey Victor', 'Victor', or 'OK Victor', (2) a clear continuation of the active conversation, or (3) a clear, unambiguous phone command meant for you. "
                + "If audio is muffled, noisy, unclear, background TV, or directed at someone else, STAY COMPLETELY SILENT — do NOT guess or call any tool. "
                + "EXACT COMMAND ACCURACY: NEVER substitute one app for another (if the user says WhatsApp, NEVER open YouTube). Only call execute_mobile_command for the EXACT app/action spoken. "
                + "Supported commands: 'open <app>', 'open whatsapp chat <name>', 'open chat <name>', 'open <app> and search <query>', 'search here <query>', 'tap search box', 'tap <label>', 'type <text>', 'press enter', 'read screen', 'dump ui tree', 'scroll down', 'scroll up', 'back', 'home', 'call <name>', 'whatsapp <name>: <message>', 'flashlight on/off', 'volume up/down', 'battery status', 'search <query>'. "
                + "Telemetry: " + tel;

        JSONObject cmdParam = new JSONObject()
                .put("type", "STRING")
                .put("description", "Exact Android command matching the user's spoken words, e.g. 'open whatsapp', 'open whatsapp chat John', 'tap search box', 'type hello', 'read screen', 'press enter', 'flashlight on'.");
        JSONObject fnDecl = new JSONObject()
                .put("name", "execute_mobile_command")
                .put("description", "Execute an Android device action matching the user's exact spoken command.")
                .put("parameters", new JSONObject()
                        .put("type", "OBJECT")
                        .put("properties", new JSONObject().put("command", cmdParam))
                        .put("required", new JSONArray().put("command")));

        JSONObject speechCfg = new JSONObject().put("voiceConfig",
                new JSONObject().put("prebuiltVoiceConfig",
                        new JSONObject().put("voiceName", activeVoiceName)));
        JSONObject genCfg = new JSONObject()
                .put("responseModalities", new JSONArray().put("AUDIO"))
                .put("temperature", 0.2)
                .put("speechConfig", speechCfg);

        JSONObject setup = new JSONObject()
                .put("model", "models/" + model)
                .put("generationConfig", genCfg)
                .put("inputAudioTranscription", new JSONObject())
                .put("outputAudioTranscription", new JSONObject())
                .put("systemInstruction", new JSONObject()
                        .put("parts", new JSONArray().put(new JSONObject().put("text", systemText))))
                .put("tools", new JSONArray().put(
                        new JSONObject().put("functionDeclarations", new JSONArray().put(fnDecl))));

        sendWsText(new JSONObject().put("setup", setup).toString());
    }

    private boolean readFramesLoop(BufferedInputStream in, long setupDeadline) throws IOException {
        ByteArrayOutputStream fragBuf = new ByteArrayOutputStream(8192);
        int fragOpcode = -1;

        while (active.get()) {
            if (!setupDone.get() && System.currentTimeMillis() > setupDeadline) {
                return false;
            }
            if (setupDone.get() && !handsFree.get() && turnFinishedOnce.get()
                    && !modelSpeaking.get()
                    && (System.currentTimeMillis() - lastActivityMs.get()) > IDLE_AUTO_CLOSE_MS) {
                stop("Session ready — tap MIC anytime.");
                return true;
            }

            int b0 = in.read();
            if (b0 == -1) {
                return turnFinishedOnce.get();
            }
            int b1 = in.read();
            if (b1 == -1) {
                return turnFinishedOnce.get();
            }
            boolean fin = (b0 & 0x80) != 0;
            int opcode = b0 & 0x0F;
            boolean masked = (b1 & 0x80) != 0;
            long payloadLen = b1 & 0x7F;
            if (payloadLen == 126) {
                int h = in.read();
                int l = in.read();
                if (h < 0 || l < 0) return turnFinishedOnce.get();
                payloadLen = ((h & 0xFFL) << 8) | (l & 0xFFL);
            } else if (payloadLen == 127) {
                payloadLen = 0L;
                for (int i = 0; i < 8; i++) {
                    int nb = in.read();
                    if (nb < 0) return turnFinishedOnce.get();
                    payloadLen = (payloadLen << 8) | (nb & 0xFFL);
                }
            }
            if (payloadLen > 8L * 1024L * 1024L) {
                throw new IOException("WebSocket frame too large: " + payloadLen);
            }
            byte[] maskKey = null;
            if (masked) {
                maskKey = readExact(in, 4);
            }
            byte[] payload = readExact(in, (int) payloadLen);
            if (masked && maskKey != null) {
                for (int i = 0; i < payload.length; i++) {
                    payload[i] ^= maskKey[i & 3];
                }
            }

            if (opcode == 0x8) {
                return turnFinishedOnce.get();
            }
            if (opcode == 0x9) {
                sendWsFrame(0xA, payload);
                continue;
            }
            if (opcode == 0xA) {
                continue;
            }
            if (opcode == 0x0) {
                fragBuf.write(payload);
                if (fin && (fragOpcode == 0x1 || fragOpcode == 0x2)) {
                    handleServerJson(fragBuf.toString("UTF-8"));
                    fragBuf.reset();
                    fragOpcode = -1;
                }
                continue;
            }
            if (opcode == 0x1 || opcode == 0x2) {
                if (fin) {
                    handleServerJson(new String(payload, StandardCharsets.UTF_8));
                } else {
                    fragBuf.reset();
                    fragBuf.write(payload);
                    fragOpcode = opcode;
                }
            }
        }
        return turnFinishedOnce.get();
    }

    private void handleServerJson(String rawJson) {
        if (rawJson == null || rawJson.isEmpty()) {
            return;
        }
        try {
            JSONObject root = new JSONObject(rawJson);

            if (root.has("setupComplete")) {
                setupDone.set(true);
                lastActivityMs.set(System.currentTimeMillis());
                initAudioPlayer();
                startMicStreamingLoop();
                if (callback != null) {
                    callback.onLiveState("listening",
                            handsFree.get()
                                    ? "VICTOR Live (full-duplex) — speak naturally, interrupt anytime."
                                    : "VICTOR Live — speak now, acting in real time.");
                }
                return;
            }

            if (root.has("goAway")) {
                if (handsFree.get()) {
                    closeSocketQuietly();
                } else {
                    stop("Live session rotated — tap MIC to reconnect.");
                }
                return;
            }

            if (root.has("toolCall")) {
                JSONObject tc = root.optJSONObject("toolCall");
                if (tc != null) {
                    handleToolCallsAsync(tc);
                }
            }

            JSONObject sc = root.optJSONObject("serverContent");
            if (sc == null) {
                return;
            }

            if (sc.optBoolean("interrupted", false)) {
                flushAudioOutput();
                modelSpeaking.set(false);
                outputTranscriptBuf = new StringBuilder();
                if (callback != null) {
                    callback.onLiveOutputLevel(0f);
                    callback.onLiveState("listening", "Listening…");
                }
            }

            JSONObject inTr = sc.optJSONObject("inputTranscription");
            if (inTr != null) {
                String txt = inTr.optString("text", "");
                if (!txt.isEmpty()) {
                    lastActivityMs.set(System.currentTimeMillis());
                    inputTranscriptBuf.append(txt);
                    lastInputTranscript = inputTranscriptBuf.toString().trim();
                    if (callback != null) {
                        callback.onLiveState(modelSpeaking.get() ? "speaking" : "listening",
                                "🎤 " + lastInputTranscript);
                    }
                }
            }

            JSONObject outTr = sc.optJSONObject("outputTranscription");
            if (outTr != null) {
                String txt = outTr.optString("text", "");
                if (!txt.isEmpty()) {
                    lastActivityMs.set(System.currentTimeMillis());
                    outputTranscriptBuf.append(txt);
                    if (callback != null) {
                        callback.onLiveState("speaking", "VICTOR: " + outputTranscriptBuf.toString().trim());
                    }
                }
            }

            JSONObject modelTurn = sc.optJSONObject("modelTurn");
            if (modelTurn != null) {
                JSONArray parts = modelTurn.optJSONArray("parts");
                if (parts != null) {
                    for (int i = 0; i < parts.length(); i++) {
                        JSONObject p = parts.optJSONObject(i);
                        if (p == null) continue;
                        JSONObject inline = p.optJSONObject("inlineData");
                        if (inline != null && !muted) {
                            String b64 = inline.optString("data", "");
                            if (!b64.isEmpty()) {
                                playPcmChunk(Base64.decode(b64, Base64.DEFAULT));
                            }
                        }
                    }
                }
            }

            if (sc.optBoolean("turnComplete", false)) {
                turnFinishedOnce.set(true);
                modelSpeaking.set(false);
                currentOutLevel = 0f;
                lastActivityMs.set(System.currentTimeMillis());
                String finalOut = outputTranscriptBuf.toString().trim();
                inputTranscriptBuf = new StringBuilder();
                outputTranscriptBuf = new StringBuilder();
                if (dspProcessor != null) {
                    dspProcessor = new VictorAudioDsp.StreamingProcessor(OUTPUT_SAMPLE_RATE, activeDspEffect);
                }
                if (callback != null) {
                    callback.onLiveOutputLevel(0f);
                    callback.onLiveState(
                            handsFree.get() ? "listening" : "idle",
                            finalOut.isEmpty()
                                    ? (handsFree.get() ? "VICTOR Live — ready for next command." : "Done — tap MIC or speak with HF ON.")
                                    : "VICTOR: " + finalOut);
                }
            }
        } catch (Exception ignored) {
        }
    }

    private String validateToolCommandAgainstTranscript(String cmd, String heardLower) {
        if (cmd == null || cmd.isEmpty()) {
            return "Ignored: empty command.";
        }
        String cmdLow = cmd.toLowerCase(Locale.ROOT);
        if (heardLower == null || heardLower.trim().isEmpty()) {
            return "Ignored: no clear speech transcript detected. Do not act on background noise.";
        }
        // Prevent common cross-app hallucinations (e.g. opening YouTube when user said WhatsApp).
        String[] guardApps = new String[]{"youtube", "whatsapp", "instagram", "telegram", "spotify", "tiktok", "netflix", "chrome", "camera", "gmail"};
        if (cmdLow.startsWith("open ") || cmdLow.startsWith("launch ") || cmdLow.startsWith("play ")) {
            for (String app : guardApps) {
                if (cmdLow.contains(app) && !heardLower.contains(app)) {
                    for (String spokenApp : guardApps) {
                        if (!spokenApp.equals(app) && heardLower.contains(spokenApp)) {
                            return "Blocked mismatch: user said '" + spokenApp + "', not '" + app + "'. Call execute_mobile_command for '" + spokenApp + "' instead.";
                        }
                    }
                    return "Blocked mismatch: user did not mention '" + app + "' ('" + heardLower + "'). Ask Sir briefly to confirm.";
                }
            }
        }
        return null;
    }

    private void handleToolCallsAsync(JSONObject toolCall) {
        JSONArray calls = toolCall.optJSONArray("functionCalls");
        if (calls == null || calls.length() == 0) {
            return;
        }
        final String heardSnapshot = (inputTranscriptBuf.length() > 0 ? inputTranscriptBuf.toString() : lastInputTranscript)
                .trim().toLowerCase(Locale.ROOT);
        new Thread(() -> {
            JSONArray responses = new JSONArray();
            for (int i = 0; i < calls.length(); i++) {
                JSONObject fc = calls.optJSONObject(i);
                if (fc == null) continue;
                String id = fc.optString("id", "");
                String name = fc.optString("name", "");
                JSONObject args = fc.optJSONObject("args");
                String resultText;
                if ("execute_mobile_command".equals(name) && args != null) {
                    String cmd = args.optString("command", "").trim();
                    String blocked = validateToolCommandAgainstTranscript(cmd, heardSnapshot);
                    if (blocked != null) {
                        resultText = blocked;
                    } else {
                        if (callback != null) {
                            callback.onLiveState("thinking", "Executing live: " + cmd);
                        }
                        resultText = VictorAssistantCore.executeNaturalCommand(appContext, cmd);
                        if (callback != null) {
                            callback.onLiveToolAction(cmd, resultText);
                        }
                    }
                } else {
                    resultText = "Unsupported tool: " + name;
                }
                try {
                    JSONObject fnResp = new JSONObject()
                            .put("name", name)
                            .put("response", new JSONObject().put("result", resultText));
                    if (!id.isEmpty()) {
                        fnResp.put("id", id);
                    }
                    responses.put(fnResp);
                } catch (Exception ignored) {
                }
            }
            try {
                JSONObject msg = new JSONObject().put("toolResponse",
                        new JSONObject().put("functionResponses", responses));
                sendWsText(msg.toString());
                lastActivityMs.set(System.currentTimeMillis());
            } catch (Exception ignored) {
            }
        }, "victor-live-tool").start();
    }

    @SuppressLint("MissingPermission")
    private void startMicStreamingLoop() {
        releaseMic();
        micThread = new Thread(() -> {
            int minBuf = AudioRecord.getMinBufferSize(
                    INPUT_SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
            int bufSize = Math.max(CHUNK_BYTES * 4, minBuf * 2);
            AudioRecord ar = createAudioRecord(bufSize);
            if (ar == null) {
                if (callback != null) {
                    callback.onLiveState("idle", "Microphone unavailable — grant RECORD_AUDIO in SETUP.");
                }
                return;
            }
            recorder = ar;
            boolean hasHwAec = attachAudioEffects(ar);
            byte[] buf = new byte[CHUNK_BYTES];
            try {
                ar.startRecording();
                while (active.get() && setupDone.get()) {
                    if (!handsFree.get() && turnFinishedOnce.get() && !modelSpeaking.get()
                            && (System.currentTimeMillis() - lastActivityMs.get()) > IDLE_AUTO_CLOSE_MS) {
                        stop("Live turn complete — tap MIC anytime.");
                        return;
                    }
                    int read = ar.read(buf, 0, CHUNK_BYTES);
                    if (read <= 0) {
                        continue;
                    }
                    float level = VictorAudioDsp.computeRmsLevel(buf, read);
                    if (callback != null) {
                        callback.onLiveInputLevel(level);
                    }
                    long now = System.currentTimeMillis();
                    if (level >= 0.032f) {
                        lastVoiceEnergyMs.set(now);
                        lastActivityMs.set(now);
                    }
                    // Local noise gate: skip pure silence/hiss/clicks; keep 650 ms hang time so word endings are intact.
                    if ((now - lastVoiceEnergyMs.get()) > 650L) {
                        continue;
                    }
                    // If hardware AEC is unavailable, suppress faint speaker echo while still allowing loud barge-in.
                    if (!hasHwAec && modelSpeaking.get() && level < Math.max(0.14f, currentOutLevel * 1.15f)) {
                        continue;
                    }
                    String b64 = Base64.encodeToString(buf, 0, read, Base64.NO_WRAP);
                    JSONObject msg = new JSONObject().put("realtimeInput",
                            new JSONObject().put("audio",
                                    new JSONObject()
                                            .put("data", b64)
                                            .put("mimeType", "audio/pcm;rate=16000")));
                    sendWsText(msg.toString());
                }
            } catch (Exception ignored) {
            } finally {
                releaseMic();
                if (callback != null) {
                    callback.onLiveInputLevel(0f);
                }
            }
        }, "victor-live-mic");
        micThread.setDaemon(true);
        micThread.start();
    }

    @SuppressLint("MissingPermission")
    private AudioRecord createAudioRecord(int bufSize) {
        int[] sources = new int[]{
                MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                MediaRecorder.AudioSource.MIC
        };
        for (int src : sources) {
            try {
                AudioRecord ar = new AudioRecord(
                        src, INPUT_SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufSize);
                if (ar.getState() == AudioRecord.STATE_INITIALIZED) {
                    return ar;
                }
                ar.release();
            } catch (Exception ignored) {
            }
        }
        return null;
    }

    private boolean attachAudioEffects(AudioRecord ar) {
        boolean hasAec = false;
        try {
            int sid = ar.getAudioSessionId();
            if (AcousticEchoCanceler.isAvailable()) {
                aec = AcousticEchoCanceler.create(sid);
                if (aec != null) {
                    aec.setEnabled(true);
                    hasAec = true;
                }
            }
            if (NoiseSuppressor.isAvailable()) {
                ns = NoiseSuppressor.create(sid);
                if (ns != null) {
                    ns.setEnabled(true);
                }
            }
        } catch (Exception ignored) {
        }
        return hasAec;
    }

    private void initAudioPlayer() {
        releasePlayer();
        int minBuf = AudioTrack.getMinBufferSize(
                OUTPUT_SAMPLE_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
        AudioTrack at = new AudioTrack.Builder()
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANT)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build())
                .setAudioFormat(new AudioFormat.Builder()
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setSampleRate(OUTPUT_SAMPLE_RATE)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .build())
                .setBufferSizeInBytes(Math.max(minBuf * 4, 24576))
                .setTransferMode(AudioTrack.MODE_STREAM)
                .build();
        at.play();
        player = at;
        dspProcessor = new VictorAudioDsp.StreamingProcessor(OUTPUT_SAMPLE_RATE, activeDspEffect);
        playQueue.clear();
        Thread pt = new Thread(() -> {
            while (active.get() && player == at) {
                try {
                    byte[] pcm = playQueue.poll(120, TimeUnit.MILLISECONDS);
                    if (pcm == null || pcm.length < 2) {
                        continue;
                    }
                    VictorAudioDsp.StreamingProcessor dsp = dspProcessor;
                    if (dsp == null) {
                        dsp = new VictorAudioDsp.StreamingProcessor(OUTPUT_SAMPLE_RATE, activeDspEffect);
                        dspProcessor = dsp;
                    }
                    byte[] processed = dsp.process(pcm, pcm.length);
                    if (processed.length < 2) {
                        continue;
                    }
                    modelSpeaking.set(true);
                    lastActivityMs.set(System.currentTimeMillis());
                    float lvl = VictorAudioDsp.computeRmsLevel(processed, processed.length);
                    currentOutLevel = lvl;
                    if (callback != null) {
                        callback.onLiveOutputLevel(lvl);
                    }
                    at.write(processed, 0, processed.length);
                } catch (InterruptedException ignored) {
                    return;
                } catch (Exception ignored) {
                }
            }
        }, "victor-live-play");
        pt.setDaemon(true);
        playbackThread = pt;
        pt.start();
    }

    private void playPcmChunk(byte[] pcm) {
        if (pcm == null || pcm.length < 2) {
            return;
        }
        if (player == null) {
            initAudioPlayer();
        }
        // Non-blocking enqueue so WebSocket readFramesLoop never stalls on AudioTrack.write().
        if (!playQueue.offer(pcm)) {
            playQueue.poll();
            playQueue.offer(pcm);
        }
    }

    private void flushAudioOutput() {
        playQueue.clear();
        AudioTrack at = player;
        if (at != null) {
            try {
                at.pause();
                at.flush();
                at.play();
            } catch (Exception ignored) {
            }
        }
        currentOutLevel = 0f;
    }

    private void releaseMic() {
        if (aec != null) {
            try { aec.release(); } catch (Exception ignored) {}
            aec = null;
        }
        if (ns != null) {
            try { ns.release(); } catch (Exception ignored) {}
            ns = null;
        }
        AudioRecord ar = recorder;
        recorder = null;
        if (ar != null) {
            try {
                if (ar.getRecordingState() == AudioRecord.RECORDSTATE_RECORDING) {
                    ar.stop();
                }
            } catch (Exception ignored) {}
            try { ar.release(); } catch (Exception ignored) {}
        }
    }

    private void releasePlayer() {
        playQueue.clear();
        Thread pt = playbackThread;
        playbackThread = null;
        if (pt != null) {
            pt.interrupt();
        }
        AudioTrack at = player;
        player = null;
        if (at != null) {
            try { at.pause(); at.flush(); at.stop(); } catch (Exception ignored) {}
            try { at.release(); } catch (Exception ignored) {}
        }
        currentOutLevel = 0f;
    }

    private void releaseAudio() {
        releaseMic();
        releasePlayer();
    }

    private void sendWsText(String text) throws IOException {
        sendWsFrame(0x1, text.getBytes(StandardCharsets.UTF_8));
    }

    private void sendWsFrame(int opcode, byte[] payload) throws IOException {
        OutputStream out = wsOut;
        if (out == null) {
            throw new IOException("WebSocket output closed.");
        }
        byte[] data = payload == null ? new byte[0] : payload;
        byte[] mask = new byte[4];
        RNG.nextBytes(mask);
        ByteArrayOutputStream frame = new ByteArrayOutputStream(data.length + 14);
        frame.write(0x80 | (opcode & 0x0F));
        if (data.length < 126) {
            frame.write(0x80 | data.length);
        } else if (data.length <= 65535) {
            frame.write(0x80 | 126);
            frame.write((data.length >> 8) & 0xFF);
            frame.write(data.length & 0xFF);
        } else {
            frame.write(0x80 | 127);
            long len = data.length;
            for (int i = 7; i >= 0; i--) {
                frame.write((int) ((len >> (8 * i)) & 0xFF));
            }
        }
        frame.write(mask);
        byte[] masked = new byte[data.length];
        for (int i = 0; i < data.length; i++) {
            masked[i] = (byte) (data[i] ^ mask[i & 3]);
        }
        frame.write(masked);
        synchronized (sendLock) {
            out.write(frame.toByteArray());
            out.flush();
        }
    }

    private void closeSocketGracefully(int code, String reason) {
        try {
            byte[] r = reason.getBytes(StandardCharsets.UTF_8);
            byte[] body = new byte[2 + r.length];
            body[0] = (byte) ((code >> 8) & 0xFF);
            body[1] = (byte) (code & 0xFF);
            System.arraycopy(r, 0, body, 2, r.length);
            sendWsFrame(0x8, body);
        } catch (Exception ignored) {
        }
        closeSocketQuietly();
    }

    private void closeSocketQuietly() {
        SSLSocket s = socket;
        socket = null;
        wsOut = null;
        if (s != null) {
            try { s.close(); } catch (Exception ignored) {}
        }
    }

    private static byte[] readExact(InputStream in, int len) throws IOException {
        byte[] buf = new byte[len];
        int off = 0;
        while (off < len) {
            int n = in.read(buf, off, len - off);
            if (n < 0) {
                throw new EOFException("Unexpected end of WebSocket stream.");
            }
            off += n;
        }
        return buf;
    }
}
