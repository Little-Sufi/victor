package com.victor.assistant;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * Dedicated in-app VICTOR Voice Engine for Android.
 *
 * Captures 16 kHz mono PCM16 directly via AudioRecord with adaptive noise-floor VAD
 * and silence endpointing — completely replacing Android's native Google voice search
 * popup modal. Transcribes captured audio via the user's configured AI provider
 * (Gemini multimodal audio, Groq Whisper, or OpenAI Whisper) and also plays back
 * DSP-filtered VICTOR speech through AudioTrack with live Orb level metering.
 */
public final class VictorVoiceEngine {
    public static final int SAMPLE_RATE = 16000;
    private static final int FRAME_SAMPLES = 320; // 20 ms
    private static final int FRAME_BYTES = FRAME_SAMPLES * 2;
    private static final long MAX_UTTERANCE_MS = 10000L;
    private static final long NO_SPEECH_TIMEOUT_MS = 5000L;
    private static final long END_SILENCE_MS = 450L;
    private static final int CALIBRATION_FRAMES = 6; // ~120 ms

    public interface Listener {
        void onStateChanged(String status, String subtitle);

        void onInputLevel(float level);

        void onOutputLevel(float level);

        void onTranscript(String transcript);

        default void onAudioTurnResult(String heard, String cmd, String reply) {
            onTranscript(heard);
        }

        void onError(String message);
    }

    private final Context appContext;
    private final Listener listener;
    private final AtomicBoolean listening = new AtomicBoolean(false);
    private final AtomicBoolean finishRequested = new AtomicBoolean(false);
    private final AtomicBoolean cancelRequested = new AtomicBoolean(false);
    private final AtomicBoolean playbackCancelled = new AtomicBoolean(false);
    private volatile AudioTrack activeTrack;
    private volatile Thread captureThread;
    private volatile Thread playbackThread;

    public VictorVoiceEngine(Context context, Listener listener) {
        this.appContext = context.getApplicationContext();
        this.listener = listener;
    }

    public boolean isListening() {
        return listening.get();
    }

    public boolean hasAudioTranscriptionProvider() {
        SharedPreferences prefs = appContext.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, "").trim();
        String geminiKey = prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, "").trim();
        if ("gemini".equals(provider) && (!apiKey.isEmpty() || !geminiKey.isEmpty())) {
            return true;
        }
        if (("groq".equals(provider) || "openai".equals(provider)) && !apiKey.isEmpty()) {
            return true;
        }
        return !geminiKey.isEmpty();
    }

    public void finishUtterance() {
        if (listening.get()) {
            finishRequested.set(true);
        }
    }

    public void cancelListening() {
        cancelRequested.set(true);
        finishRequested.set(false);
        listening.set(false);
        if (listener != null) {
            listener.onInputLevel(0f);
        }
    }

    public void stopPlayback() {
        playbackCancelled.set(true);
        AudioTrack track = activeTrack;
        if (track != null) {
            try {
                track.pause();
                track.flush();
                track.stop();
            } catch (Exception ignored) {
            }
        }
        if (listener != null) {
            listener.onOutputLevel(0f);
        }
    }

    public void release() {
        cancelListening();
        stopPlayback();
    }

    @SuppressLint("MissingPermission")
    public void startListening() {
        startListening(false);
    }

    @SuppressLint("MissingPermission")
    public void startListening(boolean continuousWait) {
        if (listening.get()) {
            // Second tap while listening ends the utterance cleanly and transcribes it.
            finishUtterance();
            return;
        }
        stopPlayback();
        cancelRequested.set(false);
        finishRequested.set(false);
        listening.set(true);

        if (listener != null) {
            listener.onStateChanged("listening",
                    continuousWait
                            ? "VICTOR listening quietly (local gate) — say 'Hey Victor'…"
                            : "VICTOR listening… tap STOP when finished.");
        }

        captureThread = new Thread(() -> captureLoop(continuousWait), "victor-voice-capture");
        captureThread.setDaemon(true);
        captureThread.start();
    }

    @SuppressLint("MissingPermission")
    private void captureLoop(boolean continuousWait) {
        int minBuf = AudioRecord.getMinBufferSize(
                SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        int bufSize = Math.max(FRAME_BYTES * 8, minBuf * 2);

        AudioRecord recorder = createAudioRecord(bufSize);
        if (recorder == null) {
            listening.set(false);
            if (listener != null) {
                listener.onError("Microphone unavailable. Grant RECORD_AUDIO permission in SETUP.");
            }
            return;
        }

        ByteArrayOutputStream pcmBuffer = new ByteArrayOutputStream(SAMPLE_RATE * 2 * 5);
        final int preRollFrames = 8; // 160 ms pre-roll while waiting locally
        java.util.ArrayDeque<byte[]> preRoll = new java.util.ArrayDeque<>(preRollFrames + 1);
        byte[] frame = new byte[FRAME_BYTES];
        boolean speechStarted = false;
        int speechFrames = 0;
        int totalSpeechFrames = 0;
        int firstSpeechByte = -1;
        int lastSpeechByte = -1;
        int calCount = 0;
        float noiseFloor = 0.025f;
        float peakLevel = 0f;
        long speechStartMs = 0L;
        long lastSpeechMs = 0L;
        long lastUiTickMs = 0L;
        long startMs = System.currentTimeMillis();

        try {
            recorder.startRecording();
            while (listening.get() && !cancelRequested.get() && !finishRequested.get()) {
                int read = recorder.read(frame, 0, FRAME_BYTES);
                if (read <= 0) {
                    continue;
                }
                float level = VictorAudioDsp.computeRmsLevel(frame, read);
                if (level > peakLevel) {
                    peakLevel = level;
                }
                long now = System.currentTimeMillis();
                long elapsed = now - startMs;

                if (calCount < CALIBRATION_FRAMES) {
                    noiseFloor = ((noiseFloor * calCount) + level) / (calCount + 1);
                    calCount++;
                    continue;
                }

                // computeRmsLevel scales raw RMS by 4.5x -> 0.11f ≈ 0.024 raw RMS (-32 dBFS).
                float threshold = Math.max(0.11f, Math.min(0.38f, noiseFloor * 2.6f + 0.055f));
                boolean isVoiced = level >= threshold;

                if (listener != null && (!continuousWait || speechStarted || isVoiced)) {
                    listener.onInputLevel(isVoiced ? level : Math.min(level * 0.35f, 0.04f));
                }

                if (isVoiced) {
                    speechFrames++;
                    if (speechFrames >= 3) {
                        totalSpeechFrames++;
                        if (!speechStarted) {
                            speechStarted = true;
                            speechStartMs = now;
                            pcmBuffer.reset();
                            while (!preRoll.isEmpty()) {
                                byte[] pre = preRoll.removeFirst();
                                pcmBuffer.write(pre, 0, pre.length);
                            }
                            firstSpeechByte = 0;
                        }
                        pcmBuffer.write(frame, 0, read);
                        lastSpeechByte = pcmBuffer.size();
                        lastSpeechMs = now;
                    } else if (!speechStarted) {
                        byte[] copy = new byte[read];
                        System.arraycopy(frame, 0, copy, 0, read);
                        preRoll.addLast(copy);
                        while (preRoll.size() > preRollFrames) preRoll.removeFirst();
                    } else {
                        pcmBuffer.write(frame, 0, read);
                    }
                } else {
                    speechFrames = 0;
                    noiseFloor = noiseFloor * 0.96f + level * 0.04f;
                    if (!speechStarted) {
                        byte[] copy = new byte[read];
                        System.arraycopy(frame, 0, copy, 0, read);
                        preRoll.addLast(copy);
                        while (preRoll.size() > preRollFrames) preRoll.removeFirst();
                    } else {
                        pcmBuffer.write(frame, 0, read);
                    }
                }

                if (listener != null && speechStarted && (now - lastUiTickMs >= 350L)) {
                    lastUiTickMs = now;
                    String sec = String.format(Locale.US, "%.1fs", (now - speechStartMs) / 1000.0);
                    listener.onStateChanged("listening", "VICTOR hearing you (" + sec + ")…");
                }

                if (speechStarted && (now - lastSpeechMs) >= END_SILENCE_MS) {
                    break;
                }
                if (speechStarted && (now - speechStartMs) >= MAX_UTTERANCE_MS) {
                    break;
                }
                if (!continuousWait && !speechStarted && elapsed >= NO_SPEECH_TIMEOUT_MS) {
                    break;
                }
            }
        } catch (Exception e) {
            listening.set(false);
            if (listener != null) {
                listener.onError("Audio capture error: " + e.getMessage());
            }
            safeReleaseRecord(recorder);
            return;
        } finally {
            safeReleaseRecord(recorder);
            listening.set(false);
            if (listener != null) {
                listener.onInputLevel(0f);
            }
        }

        if (cancelRequested.get()) {
            if (listener != null) {
                listener.onStateChanged("idle", "Listening cancelled.");
            }
            return;
        }

        // Strict local rejection: never upload silence, clicks, fan hum, or short taps to Gemini.
        if ((!speechStarted || totalSpeechFrames < 8) && !finishRequested.get()) {
            if (listener != null) {
                listener.onStateChanged("idle",
                        "No clear speech detected (peak " + Math.round(peakLevel * 100) + "%).");
            }
            return;
        }

        byte[] rawPcm = pcmBuffer.toByteArray();
        // 0.30s minimum @ 16 kHz mono 16-bit = 9600 bytes.
        if (rawPcm.length < 9600) {
            if (listener != null) {
                listener.onStateChanged("idle", "Audio too short — speak clearly.");
            }
            return;
        }

        // Trim dead silence padding (keep 160 ms each side = 5120 bytes) to cut upload size 2x-4x.
        byte[] pcmBytes = rawPcm;
        if (firstSpeechByte >= 0 && lastSpeechByte > firstSpeechByte) {
            int pad = 5120;
            int from = Math.max(0, (firstSpeechByte - pad) & ~1);
            int to = Math.min(rawPcm.length, (lastSpeechByte + pad) & ~1);
            if (to - from >= 6400 && (to - from) < rawPcm.length) {
                pcmBytes = new byte[to - from];
                System.arraycopy(rawPcm, from, pcmBytes, 0, pcmBytes.length);
            }
        }

        if (listener != null) {
            listener.onStateChanged("thinking", "VICTOR acting on your voice…");
        }

        byte[] normalizedPcm = VictorAudioDsp.normalizeQuietPcm16(pcmBytes);
        byte[] wav = VictorAudioDsp.wrapPcm16AsWav(normalizedPcm, SAMPLE_RATE, 1);
        String single = executeAudioTurnSingleCall(wav);
        if (cancelRequested.get()) {
            return;
        }
        if (single != null && single.startsWith("__JSON__:")) {
            try {
                JSONObject obj = new JSONObject(single.substring(9));
                String heard = obj.optString("heard", "").trim();
                boolean directed = obj.optBoolean("directed", false);
                String cmd = obj.optString("cmd", "").trim();
                String reply = obj.optString("reply", "").trim();
                if (!directed || (heard.length() < 3)) {
                    if (listener != null) {
                        listener.onStateChanged("idle", "Listening silently (not addressed to VICTOR).");
                    }
                    return;
                }
                if (!heard.isEmpty() || !cmd.isEmpty() || !reply.isEmpty()) {
                    if (listener != null) {
                        listener.onAudioTurnResult(heard, cmd, reply);
                    }
                    return;
                }
            } catch (Exception ignored) {
            }
        }
        if (single != null && single.startsWith("__ERR__:")) {
            if (listener != null) {
                listener.onError(single.substring(8).trim());
            }
            return;
        }
        if (single != null && !single.trim().isEmpty()) {
            if (listener != null) {
                listener.onTranscript(single.trim());
            }
            return;
        }
        if (listener != null) {
            listener.onError("Could not hear words clearly — try speaking again or check API Key in SETUP.");
        }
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
                        src,
                        SAMPLE_RATE,
                        AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT,
                        bufSize);
                if (ar.getState() == AudioRecord.STATE_INITIALIZED) {
                    return ar;
                }
                ar.release();
            } catch (Exception ignored) {
            }
        }
        return null;
    }

    private static void safeReleaseRecord(AudioRecord ar) {
        if (ar == null) {
            return;
        }
        try {
            if (ar.getRecordingState() == AudioRecord.RECORDSTATE_RECORDING) {
                ar.stop();
            }
        } catch (Exception ignored) {
        }
        try {
            ar.release();
        } catch (Exception ignored) {
        }
    }

    /**
     * Plays a synthesized WAV file through VICTOR's local DSP pipeline and AudioTrack
     * while reporting live output levels to animate the Arc-Aurora Orb.
     */
    public void playWavWithDsp(File wavFile, String dspEffect, Runnable onComplete) {
        stopPlayback();
        playbackCancelled.set(false);
        playbackThread = new Thread(() -> {
            AudioTrack track = null;
            try {
                byte[] wavBytes = readFileBytes(wavFile);
                VictorAudioDsp.WavData wav = VictorAudioDsp.parseWavPcm(wavBytes);
                if (wav == null || wav.pcm.length < 2) {
                    return;
                }
                byte[] processed = VictorAudioDsp.applyEffectPcm16(wav.pcm, wav.sampleRate, dspEffect);
                int channelCfg = wav.channels >= 2 ? AudioFormat.CHANNEL_OUT_STEREO : AudioFormat.CHANNEL_OUT_MONO;
                int minBuf = AudioTrack.getMinBufferSize(wav.sampleRate, channelCfg, AudioFormat.ENCODING_PCM_16BIT);
                int chunkBytes = Math.max(1024, (wav.sampleRate / 25) * wav.channels * 2);

                track = new AudioTrack.Builder()
                        .setAudioAttributes(new AudioAttributes.Builder()
                                .setUsage(AudioAttributes.USAGE_ASSISTANT)
                                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                                .build())
                        .setAudioFormat(new AudioFormat.Builder()
                                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                                .setSampleRate(wav.sampleRate)
                                .setChannelMask(channelCfg)
                                .build())
                        .setBufferSizeInBytes(Math.max(minBuf, chunkBytes * 2))
                        .setTransferMode(AudioTrack.MODE_STREAM)
                        .build();

                activeTrack = track;
                track.play();
                int offset = 0;
                while (offset < processed.length && !playbackCancelled.get()) {
                    int len = Math.min(chunkBytes, processed.length - offset);
                    if (listener != null) {
                        byte[] slice = new byte[len];
                        System.arraycopy(processed, offset, slice, 0, len);
                        listener.onOutputLevel(VictorAudioDsp.computeRmsLevel(slice, len));
                    }
                    int written = track.write(processed, offset, len);
                    if (written <= 0) {
                        break;
                    }
                    offset += written;
                }
            } catch (Exception ignored) {
            } finally {
                if (activeTrack == track) {
                    activeTrack = null;
                }
                if (track != null) {
                    try {
                        track.stop();
                    } catch (Exception ignored) {
                    }
                    try {
                        track.release();
                    } catch (Exception ignored) {
                    }
                }
                if (listener != null) {
                    listener.onOutputLevel(0f);
                }
                // Best-effort cleanup of temp synthesis file.
                if (wavFile != null && wavFile.exists()) {
                    //noinspection ResultOfMethodCallIgnored
                    wavFile.delete();
                }
                if (onComplete != null && !playbackCancelled.get()) {
                    onComplete.run();
                }
            }
        }, "victor-voice-dsp-play");
        playbackThread.setDaemon(true);
        playbackThread.start();
    }

    public boolean hasGeminiKey() {
        return !getActiveGeminiKey().isEmpty();
    }

    private String getActiveGeminiKey() {
        SharedPreferences prefs = appContext.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = VictorAssistantCore.sanitizeApiKey(prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, ""));
        String geminiKey = VictorAssistantCore.sanitizeApiKey(prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, ""));
        if ("gemini".equals(provider) && !apiKey.isEmpty()) {
            return apiKey;
        }
        return geminiKey;
    }

    /**
     * Streams VICTOR neural speech (Charon / Fenrir) in real time via Gemini's v1beta
     * Interactions SSE stream (audio/l16, 24 kHz mono) directly through the click-free
     * stateful VictorAudioDsp.StreamingProcessor into AudioTrack (~827 ms time-to-first-audio).
     * Returns false only if streaming cannot start before the first audio chunk arrives, so
     * callers can smoothly fall back to unary WAV TTS or local on-device TTS.
     */
    public boolean streamGeminiSpeech(String text, VictorAudioDsp.VoicePreset preset, Runnable onComplete) {
        String apiKey = getActiveGeminiKey();
        if (apiKey.isEmpty() || text == null || text.trim().isEmpty()) {
            return false;
        }
        stopPlayback();
        playbackCancelled.set(false);
        String spoken = text.trim();
        if (spoken.length() > 650) {
            spoken = spoken.substring(0, 650);
        }
        String voice = (preset != null && preset.providerVoice != null) ? preset.providerVoice : "Charon";
        String style = (preset != null && preset.styleDirection != null) ? preset.styleDirection : "";
        String dspEffect = (preset != null && preset.dspEffect != null) ? preset.dspEffect : "metallic_bass";

        String[] models = new String[]{"gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"};
        for (String model : models) {
            if (playbackCancelled.get()) {
                return true;
            }
            if (VictorAssistantCore.isModelTemporarilyOverloaded(model)) {
                continue;
            }
            if (tryInteractionsStreamTts(apiKey, model, spoken, voice, style, dspEffect, onComplete)) {
                return true;
            }
        }
        return false;
    }

    private boolean tryInteractionsStreamTts(
            String apiKey,
            String model,
            String text,
            String voice,
            String style,
            String dspEffect,
            Runnable onComplete) {
        HttpURLConnection conn = null;
        AudioTrack track = null;
        boolean playedAnyAudio = false;
        try {
            URL url = new URL("https://generativelanguage.googleapis.com/v1beta/interactions");
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("Accept", "text/event-stream");
            conn.setRequestProperty("x-goog-api-key", apiKey);
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(12000);
            conn.setDoOutput(true);

            JSONObject textBlock = new JSONObject()
                    .put("type", "text")
                    .put("text", text);
            if (!style.isEmpty()) {
                textBlock.put("annotations", new JSONArray().put(
                        new JSONObject()
                                .put("type", "speech_metadata")
                                .put("style", style)));
            }
            JSONObject body = new JSONObject()
                    .put("model", model)
                    .put("input", new JSONArray().put(
                            new JSONObject()
                                    .put("type", "user_input")
                                    .put("content", new JSONArray().put(textBlock))))
                    .put("response_format", new JSONObject()
                            .put("type", "audio")
                            .put("mime_type", "audio/l16")
                            .put("sample_rate", 24000))
                    .put("generation_config", new JSONObject()
                            .put("speech_config", new JSONArray().put(
                                    new JSONObject().put("voice", voice))))
                    .put("stream", true);

            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                if (code == 503 || code == 429) {
                    VictorAssistantCore.markGeminiModelOverloaded(model);
                }
                return false;
            }

            final int sampleRate = 24000;
            int minBuf = AudioTrack.getMinBufferSize(sampleRate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT);
            track = new AudioTrack.Builder()
                    .setAudioAttributes(new AudioAttributes.Builder()
                            .setUsage(AudioAttributes.USAGE_ASSISTANT)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                            .build())
                    .setAudioFormat(new AudioFormat.Builder()
                            .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                            .setSampleRate(sampleRate)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                            .build())
                    .setBufferSizeInBytes(Math.max(minBuf * 2, 8192))
                    .setTransferMode(AudioTrack.MODE_STREAM)
                    .build();
            activeTrack = track;
            VictorAudioDsp.StreamingProcessor dsp = new VictorAudioDsp.StreamingProcessor(sampleRate, dspEffect);

            try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = br.readLine()) != null && !playbackCancelled.get()) {
                    String trimmed = line.trim();
                    if (!trimmed.startsWith("data:")) {
                        continue;
                    }
                    String data = trimmed.substring(5).trim();
                    if (data.isEmpty() || "[DONE]".equals(data)) {
                        break;
                    }
                    JSONObject ev;
                    try {
                        ev = new JSONObject(data);
                    } catch (Exception ignored) {
                        continue;
                    }
                    if (!"step.delta".equals(ev.optString("event_type"))) {
                        continue;
                    }
                    JSONObject delta = ev.optJSONObject("delta");
                    if (delta == null || !"audio".equals(delta.optString("type"))) {
                        continue;
                    }
                    String b64 = delta.optString("data", "");
                    if (b64.isEmpty()) {
                        continue;
                    }
                    byte[] pcm = Base64.decode(b64, Base64.DEFAULT);
                    if (pcm == null || pcm.length < 2) {
                        continue;
                    }
                    byte[] processed = dsp.process(pcm, pcm.length);
                    if (processed.length < 2) {
                        continue;
                    }
                    if (!playedAnyAudio) {
                        playedAnyAudio = true;
                        track.play();
                    }
                    if (listener != null) {
                        listener.onOutputLevel(VictorAudioDsp.computeRmsLevel(processed, processed.length));
                    }
                    track.write(processed, 0, processed.length);
                }
            }
            return playedAnyAudio;
        } catch (Exception ignored) {
            return playedAnyAudio;
        } finally {
            if (activeTrack == track) {
                activeTrack = null;
            }
            if (track != null) {
                try {
                    track.stop();
                } catch (Exception ignored) {
                }
                try {
                    track.release();
                } catch (Exception ignored) {
                }
            }
            if (conn != null) {
                conn.disconnect();
            }
            if (listener != null) {
                listener.onOutputLevel(0f);
            }
            if (playedAnyAudio && onComplete != null && !playbackCancelled.get()) {
                onComplete.run();
            }
        }
    }

    /**
     * Synthesizes VICTOR speech using Gemini's neural voices (Charon / Fenrir) matching
     * PC core/voice_profiles.py tone directions, writing a playable 24 kHz mono WAV file.
     * Falls back cleanly across gemini-3.8-flash-lite-tts, gemini-3.8-flash-tts, and
     * legacy gemini-2.5-flash-preview-tts. Returns false if offline/unconfigured so the
     * caller can smoothly fall back to on-device TextToSpeech + VictorAudioDsp.
     */
    public boolean synthesizeGeminiSpeech(String text, VictorAudioDsp.VoicePreset preset, File outWav) {
        String apiKey = getActiveGeminiKey();
        if (apiKey.isEmpty() || text == null || text.trim().isEmpty() || outWav == null) {
            return false;
        }
        String spoken = text.trim();
        if (spoken.length() > 650) {
            spoken = spoken.substring(0, 650);
        }
        String voice = (preset != null && preset.providerVoice != null) ? preset.providerVoice : "Charon";
        String style = (preset != null && preset.styleDirection != null) ? preset.styleDirection : "";

        // Primary: v1beta Interactions API (gemini-3.8-flash-lite-tts for low latency, then studio flash-tts).
        String[] interactionModels = new String[]{"gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"};
        for (String ttsModel : interactionModels) {
            if (playbackCancelled.get()) {
                return false;
            }
            if (VictorAssistantCore.isModelTemporarilyOverloaded(ttsModel)) {
                continue;
            }
            if (tryInteractionsTts(apiKey, ttsModel, spoken, voice, style, outWav)) {
                return true;
            }
        }

        // Fallback: legacy generateContent audio modality (returns raw L16 PCM or WAV).
        if (!playbackCancelled.get() && !VictorAssistantCore.isModelTemporarilyOverloaded("gemini-2.5-flash-preview-tts")) {
            return tryGenerateContentTts(apiKey, "gemini-2.5-flash-preview-tts", spoken, voice, outWav);
        }
        return false;
    }

    private boolean tryInteractionsTts(String apiKey, String model, String text, String voice, String style, File outWav) {
        try {
            URL url = new URL("https://generativelanguage.googleapis.com/v1beta/interactions");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("x-goog-api-key", apiKey);
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(12000);
            conn.setDoOutput(true);

            JSONObject textBlock = new JSONObject()
                    .put("type", "text")
                    .put("text", text);
            if (!style.isEmpty()) {
                textBlock.put("annotations", new JSONArray().put(
                        new JSONObject()
                                .put("type", "speech_metadata")
                                .put("style", style)));
            }
            JSONObject body = new JSONObject()
                    .put("model", model)
                    .put("input", new JSONArray().put(
                            new JSONObject()
                                    .put("type", "user_input")
                                    .put("content", new JSONArray().put(textBlock))))
                    .put("response_format", new JSONObject().put("type", "audio"))
                    .put("generation_config", new JSONObject()
                            .put("speech_config", new JSONArray().put(
                                    new JSONObject().put("voice", voice))));

            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = conn.getResponseCode();
            String resp = readStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
            if (code < 200 || code >= 300) {
                if (code == 503 || code == 429) {
                    VictorAssistantCore.markGeminiModelOverloaded(model);
                }
                return false;
            }
            String b64Audio = extractInteractionsAudioBase64(resp);
            if (b64Audio == null || b64Audio.isEmpty()) {
                return false;
            }
            byte[] decoded = Base64.decode(b64Audio, Base64.DEFAULT);
            return writeAudioAsWav(decoded, "audio/wav", outWav);
        } catch (Exception ignored) {
            return false;
        }
    }

    private String extractInteractionsAudioBase64(String resp) {
        try {
            JSONObject root = new JSONObject(resp);
            JSONArray steps = root.optJSONArray("steps");
            if (steps != null) {
                for (int i = steps.length() - 1; i >= 0; i--) {
                    JSONObject step = steps.optJSONObject(i);
                    if (step == null || !"model_output".equals(step.optString("type"))) continue;
                    JSONArray content = step.optJSONArray("content");
                    if (content == null) continue;
                    for (int j = content.length() - 1; j >= 0; j--) {
                        JSONObject item = content.optJSONObject(j);
                        if (item != null && "audio".equals(item.optString("type"))) {
                            String data = item.optString("data", "");
                            if (!data.isEmpty()) {
                                return data;
                            }
                        }
                    }
                }
            }
            JSONObject outAudio = root.optJSONObject("output_audio");
            if (outAudio != null) {
                return outAudio.optString("data", "");
            }
        } catch (Exception ignored) {
        }
        return "";
    }

    private boolean tryGenerateContentTts(String apiKey, String model, String text, String voice, File outWav) {
        try {
            URL url = new URL("https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("x-goog-api-key", apiKey);
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(12000);
            conn.setDoOutput(true);

            JSONObject part = new JSONObject().put("text", text);
            JSONObject speechCfg = new JSONObject().put("voiceConfig",
                    new JSONObject().put("prebuiltVoiceConfig",
                            new JSONObject().put("voiceName", voice)));
            JSONObject genCfg = new JSONObject()
                    .put("responseModalities", new JSONArray().put("AUDIO"))
                    .put("speechConfig", speechCfg);
            JSONObject body = new JSONObject()
                    .put("contents", new JSONArray().put(
                            new JSONObject().put("parts", new JSONArray().put(part))))
                    .put("generationConfig", genCfg);

            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = conn.getResponseCode();
            String resp = readStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
            if (code < 200 || code >= 300) {
                if (code == 503 || code == 429) {
                    VictorAssistantCore.markGeminiModelOverloaded(model);
                }
                return false;
            }
            JSONArray candidates = new JSONObject(resp).optJSONArray("candidates");
            if (candidates == null || candidates.length() == 0) {
                return false;
            }
            JSONArray parts = candidates.getJSONObject(0).getJSONObject("content").getJSONArray("parts");
            for (int i = 0; i < parts.length(); i++) {
                JSONObject inline = parts.getJSONObject(i).optJSONObject("inlineData");
                if (inline != null && !inline.optString("data", "").isEmpty()) {
                    String mime = inline.optString("mimeType", "audio/L16;rate=24000");
                    byte[] decoded = Base64.decode(inline.getString("data"), Base64.DEFAULT);
                    return writeAudioAsWav(decoded, mime, outWav);
                }
            }
        } catch (Exception ignored) {
        }
        return false;
    }

    private static boolean writeAudioAsWav(byte[] decoded, String mimeType, File outWav) {
        if (decoded == null || decoded.length < 44) {
            return false;
        }
        boolean isRiff = decoded[0] == 'R' && decoded[1] == 'I' && decoded[2] == 'F' && decoded[3] == 'F';
        byte[] wavBytes;
        if (isRiff) {
            wavBytes = decoded;
        } else {
            int rate = 24000;
            if (mimeType != null) {
                java.util.regex.Matcher rm = java.util.regex.Pattern.compile("rate=(\\d+)").matcher(mimeType);
                if (rm.find()) {
                    try {
                        rate = Math.max(8000, Math.min(48000, Integer.parseInt(rm.group(1))));
                    } catch (NumberFormatException ignored) {
                    }
                }
            }
            wavBytes = VictorAudioDsp.wrapPcm16AsWav(decoded, rate, 1);
        }
        try (java.io.FileOutputStream fos = new java.io.FileOutputStream(outWav)) {
            fos.write(wavBytes);
            fos.flush();
            return outWav.exists() && outWav.length() > 44;
        } catch (Exception ignored) {
            return false;
        }
    }

    private String executeAudioTurnSingleCall(byte[] wavBytes) {
        SharedPreferences prefs = appContext.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = VictorAssistantCore.sanitizeApiKey(prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, ""));

        if ("groq".equals(provider) && !apiKey.isEmpty()) {
            return transcribeWhisper("https://api.groq.com/openai/v1/audio/transcriptions", apiKey, "whisper-large-v3-turbo", wavBytes);
        }
        if ("openai".equals(provider) && !apiKey.isEmpty()) {
            return transcribeWhisper("https://api.openai.com/v1/audio/transcriptions", apiKey, "whisper-1", wavBytes);
        }

        String activeGeminiKey = getActiveGeminiKey();
        if (activeGeminiKey.isEmpty()) {
            return "__ERR__:No API key saved yet. Tap SETUP -> API Key & Test.";
        }
        java.util.List<String> candidates = VictorAssistantCore.buildGeminiCandidates(appContext, activeGeminiKey, false, true);
        String lastErr = "__ERR__:All Gemini voice models are temporarily busy — try again in a moment.";
        int tried = 0;
        for (String m : candidates) {
            if (cancelRequested.get()) {
                return "";
            }
            if (tried >= 4) break;
            tried++;
            String res = singleCallGeminiAudio(activeGeminiKey, m, wavBytes);
            if (res != null && !res.startsWith("__ERR_RETRY__:") && !res.startsWith("__ERR__:")) {
                VictorAssistantCore.saveDiscoveredGeminiModel(appContext, m);
                return res;
            }
            if (res != null && res.startsWith("__ERR_RETRY__:")) {
                lastErr = "__ERR__:" + res.substring(14);
                continue;
            }
            return res;
        }
        return lastErr;
    }

    private String singleCallGeminiAudio(String apiKey, String model, byte[] wavBytes) {
        try {
            String base = VictorAssistantCore.getGeminiBaseUrl(apiKey);
            URL url = new URL(base + "/models/" + model + ":generateContent");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("x-goog-api-key", apiKey);
            conn.setConnectTimeout(5500);
            conn.setReadTimeout(7500);
            conn.setDoOutput(true);

            String b64 = Base64.encodeToString(wavBytes, Base64.NO_WRAP);
            String prompt = "You are VICTOR, an instant robotic AI assistant on Android. "
                    + "Listen to the audio and respond with ONLY minified JSON (no markdown): "
                    + "{\"heard\":\"exact words\",\"directed\":true/false,\"cmd\":\"short Android command or empty\",\"reply\":\"1 crisp sentence addressing Sir\"}. "
                    + "CRITICAL: If the audio is silence, static, fan hum, breathing, clicks, TV/background noise, or talking to someone else, "
                    + "DO NOT guess or invent words — return {\"heard\":\"\",\"directed\":false,\"cmd\":\"\",\"reply\":\"\"}. "
                    + "Set directed=true ONLY when clearly addressed ('Hey Victor' / 'Victor'), continuing an active chat, or giving a direct unambiguous phone command. "
                    + "NEVER substitute apps (WhatsApp != YouTube).";
            JSONObject textPart = new JSONObject().put("text", prompt);
            JSONObject audioPart = new JSONObject().put("inlineData",
                    new JSONObject().put("mimeType", "audio/wav").put("data", b64));
            JSONObject body = new JSONObject()
                    .put("contents", new JSONArray().put(
                            new JSONObject().put("parts", new JSONArray().put(textPart).put(audioPart))))
                    .put("generationConfig", new JSONObject().put("temperature", 0.1));

            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = conn.getResponseCode();
            String resp = readStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
            if (code < 200 || code >= 300) {
                String msg = extractErrorMessage(resp);
                if (code == 503 || code == 429) {
                    VictorAssistantCore.markGeminiModelOverloaded(model);
                }
                if (VictorAssistantCore.isInvalidKeyError(code, msg)) {
                    return "__ERR__:Invalid Gemini API key (" + code + "). Check SETUP -> API Key & Test.";
                }
                if (VictorAssistantCore.isRetryableModelStatus(code, msg)) {
                    return "__ERR_RETRY__:Gemini voice busy (" + code + " on " + model + "): " + msg;
                }
                return "__ERR__:Gemini voice error (" + code + "): " + msg;
            }
            JSONArray candidates = new JSONObject(resp).optJSONArray("candidates");
            if (candidates == null || candidates.length() == 0) {
                return "";
            }
            String text = candidates.getJSONObject(0).getJSONObject("content").getJSONArray("parts")
                    .getJSONObject(0).optString("text", "").trim();
            text = text.replaceFirst("^```(?:json)?\\s*", "").replaceFirst("\\s*```$", "").trim();
            if (text.startsWith("{") && text.endsWith("}")) {
                return "__JSON__:" + text;
            }
            return text;
        } catch (java.net.UnknownHostException uhe) {
            return "__ERR__:" + VictorAssistantCore.formatNetworkError(uhe);
        } catch (Exception e) {
            VictorAssistantCore.markGeminiModelOverloaded(model);
            return "__ERR_RETRY__:Voice network blip (" + model + "): " + VictorAssistantCore.formatNetworkError(e);
        }
    }

    private String transcribeAudioWav(byte[] wavBytes) {
        SharedPreferences prefs = appContext.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = VictorAssistantCore.sanitizeApiKey(prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, ""));

        if ("groq".equals(provider) && !apiKey.isEmpty()) {
            return transcribeWhisper("https://api.groq.com/openai/v1/audio/transcriptions", apiKey, "whisper-large-v3-turbo", wavBytes);
        }
        if ("openai".equals(provider) && !apiKey.isEmpty()) {
            return transcribeWhisper("https://api.openai.com/v1/audio/transcriptions", apiKey, "whisper-1", wavBytes);
        }

        String activeGeminiKey = getActiveGeminiKey();
        if (!activeGeminiKey.isEmpty()) {
            java.util.List<String> candidates = VictorAssistantCore.buildGeminiCandidates(appContext, activeGeminiKey, false, true);
            String lastErr = "__ERR__:All Gemini voice models are temporarily busy — try again in a moment.";
            int tried = 0;
            for (String m : candidates) {
                if (cancelRequested.get()) {
                    return "";
                }
                if (tried >= 5) break;
                tried++;
                String res = transcribeGemini(activeGeminiKey, m, wavBytes);
                if (res != null && !res.startsWith("__ERR_RETRY__:") && !res.startsWith("__ERR__:")) {
                    VictorAssistantCore.saveDiscoveredGeminiModel(appContext, m);
                    return res;
                }
                if (res != null && res.startsWith("__ERR_RETRY__:")) {
                    lastErr = "__ERR__:" + res.substring(14);
                    continue;
                }
                return res;
            }
            return lastErr;
        }

        return "__ERR__:No API key saved yet. Tap SETUP -> API Key & Test.";
    }

    private String transcribeGemini(String apiKey, String model, byte[] wavBytes) {
        try {
            String base = VictorAssistantCore.getGeminiBaseUrl(apiKey);
            URL url = new URL(base + "/models/" + model + ":generateContent");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("x-goog-api-key", apiKey);
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(8500);
            conn.setDoOutput(true);

            String b64 = Base64.encodeToString(wavBytes, Base64.NO_WRAP);
            JSONObject textPart = new JSONObject().put("text",
                    "Transcribe the spoken command or question verbatim into plain text only. "
                            + "Do not answer the command, do not add quotes, notes, or markdown. "
                            + "If there is no intelligible speech, output an empty string.");
            JSONObject audioPart = new JSONObject().put("inlineData",
                    new JSONObject().put("mimeType", "audio/wav").put("data", b64));
            JSONObject body = new JSONObject().put("contents", new JSONArray().put(
                    new JSONObject().put("parts", new JSONArray().put(textPart).put(audioPart))));

            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
            }
            int code = conn.getResponseCode();
            String resp = readStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
            if (code < 200 || code >= 300) {
                String msg = extractErrorMessage(resp);
                if (code == 503 || code == 429) {
                    VictorAssistantCore.markGeminiModelOverloaded(model);
                }
                if (VictorAssistantCore.isInvalidKeyError(code, msg)) {
                    return "__ERR__:Invalid Gemini API key (" + code + "). Check SETUP -> API Key & Test.";
                }
                if (VictorAssistantCore.isRetryableModelStatus(code, msg)) {
                    return "__ERR_RETRY__:Gemini voice busy (" + code + " on " + model + "): " + msg;
                }
                return "__ERR__:Gemini voice error (" + code + "): " + msg;
            }
            JSONArray candidates = new JSONObject(resp).optJSONArray("candidates");
            if (candidates == null || candidates.length() == 0) {
                return "";
            }
            JSONArray parts = candidates.getJSONObject(0).getJSONObject("content").getJSONArray("parts");
            return parts.getJSONObject(0).optString("text", "").trim();
        } catch (java.net.UnknownHostException uhe) {
            return "__ERR__:" + VictorAssistantCore.formatNetworkError(uhe);
        } catch (Exception e) {
            VictorAssistantCore.markGeminiModelOverloaded(model);
            return "__ERR_RETRY__:Voice network blip (" + model + "): " + VictorAssistantCore.formatNetworkError(e);
        }
    }

    private static String extractErrorMessage(String jsonResp) {
        if (jsonResp == null || jsonResp.trim().isEmpty()) {
            return "Empty response";
        }
        try {
            JSONObject obj = new JSONObject(jsonResp);
            JSONObject err = obj.optJSONObject("error");
            if (err != null) {
                String m = err.optString("message", "").trim();
                if (!m.isEmpty()) {
                    return m.length() > 140 ? m.substring(0, 140) + "..." : m;
                }
            }
        } catch (Exception ignored) {
        }
        String flat = jsonResp.replaceAll("\\s+", " ").trim();
        return flat.length() > 140 ? flat.substring(0, 140) + "..." : flat;
    }

    private String transcribeWhisper(String endpoint, String apiKey, String model, byte[] wavBytes) {
        String boundary = "----VictorAudioBoundary" + System.currentTimeMillis();
        try {
            HttpURLConnection conn = (HttpURLConnection) new URL(endpoint).openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Authorization", "Bearer " + apiKey);
            conn.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(20000);
            conn.setDoOutput(true);

            try (OutputStream os = conn.getOutputStream()) {
                String modelPart = "--" + boundary + "\r\n"
                        + "Content-Disposition: form-data; name=\"model\"\r\n\r\n"
                        + model + "\r\n";
                os.write(modelPart.getBytes(StandardCharsets.UTF_8));

                String fileHeader = "--" + boundary + "\r\n"
                        + "Content-Disposition: form-data; name=\"file\"; filename=\"victor_cmd.wav\"\r\n"
                        + "Content-Type: audio/wav\r\n\r\n";
                os.write(fileHeader.getBytes(StandardCharsets.UTF_8));
                os.write(wavBytes);
                os.write(("\r\n--" + boundary + "--\r\n").getBytes(StandardCharsets.UTF_8));
            }
            int code = conn.getResponseCode();
            String resp = readStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
            if (code < 200 || code >= 300) {
                return "__ERR__:Voice transcription error (" + code + ").";
            }
            return new JSONObject(resp).optString("text", "").trim();
        } catch (Exception e) {
            return "__ERR__:Voice API error: " + e.getMessage();
        }
    }

    private static byte[] readFileBytes(File f) throws Exception {
        try (FileInputStream fis = new FileInputStream(f); ByteArrayOutputStream bos = new ByteArrayOutputStream()) {
            byte[] buf = new byte[4096];
            int n;
            while ((n = fis.read(buf)) != -1) {
                bos.write(buf, 0, n);
            }
            return bos.toByteArray();
        }
    }

    private static String readStream(InputStream is) throws Exception {
        if (is == null) {
            return "";
        }
        try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
            return sb.toString();
        }
    }
}
