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
    private static final long MAX_UTTERANCE_MS = 15000L;
    private static final long NO_SPEECH_TIMEOUT_MS = 7000L;
    private static final long END_SILENCE_MS = 1100L;
    private static final int CALIBRATION_FRAMES = 8; // ~160 ms

    public interface Listener {
        void onStateChanged(String status, String subtitle);

        void onInputLevel(float level);

        void onOutputLevel(float level);

        void onTranscript(String transcript);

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
            listener.onStateChanged("listening", "VICTOR listening… tap MIC again when finished.");
        }

        captureThread = new Thread(this::captureLoop, "victor-voice-capture");
        captureThread.setDaemon(true);
        captureThread.start();
    }

    @SuppressLint("MissingPermission")
    private void captureLoop() {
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

        ByteArrayOutputStream pcmBuffer = new ByteArrayOutputStream(SAMPLE_RATE * 2 * 6);
        byte[] frame = new byte[FRAME_BYTES];
        boolean speechStarted = false;
        int speechFrames = 0;
        int calCount = 0;
        float noiseFloor = 0.012f;
        float peakLevel = 0f;
        float lastSpeechMs = 0f;
        long lastUiTickMs = 0L;
        long startMs = System.currentTimeMillis();

        try {
            recorder.startRecording();
            while (listening.get() && !cancelRequested.get() && !finishRequested.get()) {
                int read = recorder.read(frame, 0, FRAME_BYTES);
                if (read <= 0) {
                    continue;
                }
                pcmBuffer.write(frame, 0, read);
                float level = VictorAudioDsp.computeRmsLevel(frame, read);
                if (level > peakLevel) {
                    peakLevel = level;
                }
                if (listener != null) {
                    listener.onInputLevel(level);
                }

                long elapsed = System.currentTimeMillis() - startMs;
                if (listener != null && elapsed - lastUiTickMs >= 450L) {
                    lastUiTickMs = elapsed;
                    String sec = String.format(Locale.US, "%.1fs", elapsed / 1000.0);
                    listener.onStateChanged("listening",
                            speechStarted
                                    ? "VICTOR hearing you (" + sec + ")… tap STOP when done."
                                    : "VICTOR listening (" + sec + ")… speak now · tap STOP to send.");
                }

                if (calCount < CALIBRATION_FRAMES) {
                    noiseFloor = ((noiseFloor * calCount) + level) / (calCount + 1);
                    calCount++;
                    continue;
                }

                float threshold = Math.max(0.032f, Math.min(0.28f, noiseFloor * 2.0f + 0.022f));
                if (level >= threshold) {
                    speechFrames++;
                    if (speechFrames >= 2) {
                        speechStarted = true;
                        lastSpeechMs = elapsed;
                    }
                } else {
                    speechFrames = 0;
                }

                if (speechStarted && (elapsed - lastSpeechMs) >= END_SILENCE_MS) {
                    break;
                }
                if (!speechStarted && elapsed >= NO_SPEECH_TIMEOUT_MS) {
                    break;
                }
                if (elapsed >= MAX_UTTERANCE_MS) {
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

        byte[] pcmBytes = pcmBuffer.toByteArray();
        // 0.35s minimum @ 16 kHz mono 16-bit = 11200 bytes.
        if (pcmBytes.length < 11200) {
            if (listener != null) {
                listener.onStateChanged("idle", "Audio too short — hold/tap MIC and speak clearly.");
            }
            return;
        }

        if (!speechStarted && !finishRequested.get() && peakLevel < 0.042f) {
            if (listener != null) {
                listener.onStateChanged("idle",
                        "No voice detected (peak " + Math.round(peakLevel * 100) + "%). Speak closer or tap MIC.");
            }
            return;
        }

        if (listener != null) {
            listener.onStateChanged("thinking", "VICTOR transcribing your voice…");
        }

        byte[] wav = VictorAudioDsp.wrapPcm16AsWav(pcmBytes, SAMPLE_RATE, 1);
        String transcript = transcribeAudioWav(wav);
        if (cancelRequested.get()) {
            return;
        }
        if (transcript == null || transcript.trim().isEmpty()) {
            if (listener != null) {
                listener.onError("Could not hear words clearly — try speaking again or check API Key in SETUP.");
            }
            return;
        }
        if (transcript.startsWith("__ERR__:")) {
            if (listener != null) {
                listener.onError(transcript.substring(8).trim());
            }
            return;
        }
        if (listener != null) {
            listener.onTranscript(transcript.trim());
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

    private String transcribeAudioWav(byte[] wavBytes) {
        SharedPreferences prefs = appContext.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(VictorAssistantCore.KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = prefs.getString(VictorAssistantCore.KEY_AI_API_KEY, "").trim();
        String geminiKey = prefs.getString(VictorAssistantCore.KEY_GEMINI_API_KEY, "").trim();
        String model = prefs.getString(VictorAssistantCore.KEY_AI_MODEL, "").trim();

        if ("groq".equals(provider) && !apiKey.isEmpty()) {
            return transcribeWhisper("https://api.groq.com/openai/v1/audio/transcriptions", apiKey, "whisper-large-v3-turbo", wavBytes);
        }
        if ("openai".equals(provider) && !apiKey.isEmpty()) {
            return transcribeWhisper("https://api.openai.com/v1/audio/transcriptions", apiKey, "whisper-1", wavBytes);
        }

        String activeGeminiKey = ("gemini".equals(provider) && !apiKey.isEmpty()) ? apiKey : geminiKey;
        if (!activeGeminiKey.isEmpty()) {
            java.util.List<String> candidates = VictorAssistantCore.buildGeminiCandidates(appContext, activeGeminiKey);
            String lastErr = "__ERR__:No active Gemini model responded.";
            int tried = 0;
            for (String m : candidates) {
                if (tried >= 5) break;
                tried++;
                String res = transcribeGemini(activeGeminiKey, m, wavBytes);
                if (res != null && !res.startsWith("__ERR_404__:") && !res.startsWith("__ERR__:")) {
                    VictorAssistantCore.saveDiscoveredGeminiModel(appContext, m);
                    return res;
                }
                if (res != null && res.startsWith("__ERR_404__:")) {
                    lastErr = "__ERR__:" + res.substring(12);
                    continue;
                }
                if (res != null && (res.contains("(429)") || res.contains("(403)"))) {
                    lastErr = res;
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
            URL url = new URL("https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent?key=" + apiKey);
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(22000);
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
                if (code == 404) {
                    return "__ERR_404__:Gemini model error (404): " + msg;
                }
                return "__ERR__:Gemini voice error (" + code + "): " + msg;
            }
            JSONArray candidates = new JSONObject(resp).optJSONArray("candidates");
            if (candidates == null || candidates.length() == 0) {
                return "";
            }
            JSONArray parts = candidates.getJSONObject(0).getJSONObject("content").getJSONArray("parts");
            return parts.getJSONObject(0).optString("text", "").trim();
        } catch (Exception e) {
            return "__ERR__:Gemini voice network error: " + e.getMessage();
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
