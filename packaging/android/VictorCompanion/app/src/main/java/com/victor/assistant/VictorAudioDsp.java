package com.victor.assistant;

import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Locale;

/**
 * Local streaming DSP effects and voice preset definitions for VICTOR Android.
 * Mirrors core/voice_profiles.py and core/live/audio_pipeline.py (StatefulAudioDSP)
 * so synthesized speech carries VICTOR's deep resonant signature locally on-device.
 */
public final class VictorAudioDsp {
    public static final class VoicePreset {
        public final String key;
        public final String providerVoice;
        public final String dspEffect;
        public final String styleDirection;
        public final float pitch;
        public final float speechRate;

        public VoicePreset(String key, String providerVoice, String dspEffect, String styleDirection, float pitch, float speechRate) {
            this.key = key;
            this.providerVoice = providerVoice;
            this.dspEffect = dspEffect;
            this.styleDirection = styleDirection;
            this.pitch = pitch;
            this.speechRate = speechRate;
        }
    }

    public static final class WavData {
        public final int sampleRate;
        public final int channels;
        public final int bitsPerSample;
        public final byte[] pcm;

        public WavData(int sampleRate, int channels, int bitsPerSample, byte[] pcm) {
            this.sampleRate = sampleRate;
            this.channels = channels;
            this.bitsPerSample = bitsPerSample;
            this.pcm = pcm;
        }
    }

    private VictorAudioDsp() {
    }

    public static VoicePreset resolvePreset(String personaRaw) {
        String key = (personaRaw == null ? "optimus_prime" : personaRaw.trim().toLowerCase(Locale.ROOT))
                .replace(' ', '_')
                .replace('-', '_');
        if (key.equals("optimus") || key.equals("prime") || key.equals("alpha") || key.equals("commander")) {
            key = "optimus_prime";
        } else if (key.equals("butler")) {
            key = "victor";
        }
        switch (key) {
            case "megatron":
                return new VoicePreset(
                        "megatron",
                        "Fenrir",
                        "metallic_bass",
                        "commanding, menacing, cold metallic baritone; dominant posture, deliberate pace, crisp consonants, controlled aggression",
                        0.62f,
                        0.92f);
            case "ultron":
                return new VoicePreset(
                        "ultron",
                        "Fenrir",
                        "radio",
                        "precise, sardonic, mechanical, philosophical, controlled; low-register confidence and clipped tactical phrasing",
                        0.78f,
                        0.97f);
            case "victor":
                return new VoicePreset(
                        "Victor",
                        "Fenrir",
                        "none",
                        "polite, concise, British butler-like, dry wit, analytical",
                        0.90f,
                        1.00f);
            case "optimus_prime":
            default:
                return new VoicePreset(
                        "optimus_prime",
                        "Charon",
                        "metallic_bass",
                        "deep, grounded, resonant alpha-leader delivery; firm downward cadence, calm authority, concise commands, controlled strength, cinematic pauses without dragging",
                        0.68f,
                        0.94f);
        }
    }

    /**
     * Softly normalizes quiet phone microphone captures (up to 3.2x gain) so speech
     * stays clear and intelligible for transcription without distorting loud input.
     */
    public static byte[] normalizeQuietPcm16(byte[] pcm16) {
        if (pcm16 == null || pcm16.length < 2) {
            return pcm16 == null ? new byte[0] : pcm16;
        }
        int usable = pcm16.length & ~1;
        int peak = 0;
        for (int i = 0; i < usable; i += 2) {
            int s = Math.abs((short) ((pcm16[i] & 0xFF) | (pcm16[i + 1] << 8)));
            if (s > peak) {
                peak = s;
            }
        }
        if (peak < 250 || peak >= 18000) {
            return pcm16;
        }
        float gain = Math.min(3.2f, 22000f / peak);
        byte[] out = new byte[usable];
        for (int i = 0; i < usable; i += 2) {
            short s = (short) ((pcm16[i] & 0xFF) | (pcm16[i + 1] << 8));
            int boosted = Math.max(-32768, Math.min(32767, Math.round(s * gain)));
            out[i] = (byte) (boosted & 0xFF);
            out[i + 1] = (byte) ((boosted >> 8) & 0xFF);
        }
        return out;
    }

    public static float computeRmsLevel(byte[] pcm16, int byteLength) {
        int usable = byteLength & ~1;
        if (pcm16 == null || usable <= 0) {
            return 0f;
        }
        int samples = usable / 2;
        double sumSq = 0.0;
        for (int i = 0; i < usable; i += 2) {
            short s = (short) ((pcm16[i] & 0xFF) | (pcm16[i + 1] << 8));
            double norm = s / 32768.0;
            sumSq += norm * norm;
        }
        double rms = Math.sqrt(sumSq / samples);
        // Scale conversational speech RMS into a responsive 0..1 visual meter.
        return (float) Math.max(0.0, Math.min(1.0, rms * 4.5));
    }

    public static byte[] wrapPcm16AsWav(byte[] pcm16, int sampleRate, int channels) {
        int dataLen = pcm16 != null ? pcm16.length : 0;
        int byteRate = sampleRate * channels * 2;
        int blockAlign = channels * 2;
        ByteBuffer hdr = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN);
        hdr.put(new byte[]{'R', 'I', 'F', 'F'});
        hdr.putInt(36 + dataLen);
        hdr.put(new byte[]{'W', 'A', 'V', 'E'});
        hdr.put(new byte[]{'f', 'm', 't', ' '});
        hdr.putInt(16);
        hdr.putShort((short) 1); // PCM
        hdr.putShort((short) channels);
        hdr.putInt(sampleRate);
        hdr.putInt(byteRate);
        hdr.putShort((short) blockAlign);
        hdr.putShort((short) 16);
        hdr.put(new byte[]{'d', 'a', 't', 'a'});
        hdr.putInt(dataLen);

        ByteArrayOutputStream out = new ByteArrayOutputStream(44 + dataLen);
        out.write(hdr.array(), 0, 44);
        if (dataLen > 0) {
            out.write(pcm16, 0, dataLen);
        }
        return out.toByteArray();
    }

    public static WavData parseWavPcm(byte[] wavBytes) {
        if (wavBytes == null || wavBytes.length < 44) {
            return null;
        }
        if (wavBytes[0] != 'R' || wavBytes[1] != 'I' || wavBytes[2] != 'F' || wavBytes[3] != 'F'
                || wavBytes[8] != 'W' || wavBytes[9] != 'A' || wavBytes[10] != 'V' || wavBytes[11] != 'E') {
            return null;
        }
        ByteBuffer buf = ByteBuffer.wrap(wavBytes).order(ByteOrder.LITTLE_ENDIAN);
        int sampleRate = 24000;
        int channels = 1;
        int bitsPerSample = 16;
        int pos = 12;
        while (pos + 8 <= wavBytes.length) {
            String chunkId = new String(wavBytes, pos, 4);
            int chunkSize = buf.getInt(pos + 4);
            int payloadStart = pos + 8;
            if (chunkSize < 0 || payloadStart + chunkSize > wavBytes.length) {
                break;
            }
            if ("fmt ".equals(chunkId) && chunkSize >= 16) {
                channels = buf.getShort(payloadStart + 2) & 0xFFFF;
                sampleRate = buf.getInt(payloadStart + 4);
                bitsPerSample = buf.getShort(payloadStart + 14) & 0xFFFF;
            } else if ("data".equals(chunkId)) {
                byte[] pcm = new byte[chunkSize];
                System.arraycopy(wavBytes, payloadStart, pcm, 0, chunkSize);
                return new WavData(Math.max(8000, sampleRate), Math.max(1, channels), bitsPerSample, pcm);
            }
            pos = payloadStart + chunkSize + (chunkSize & 1);
        }
        return null;
    }

    /**
     * Applies VICTOR's stateful comb-delay + low-pass sub-bass DSP across PCM16 bytes.
     */
    public static byte[] applyEffectPcm16(byte[] pcm16, int sampleRate, String effect) {
        String eff = effect == null ? "none" : effect.trim().toLowerCase(Locale.ROOT);
        if (pcm16 == null || pcm16.length < 2 || eff.equals("none") || eff.isEmpty()) {
            return pcm16 == null ? new byte[0] : pcm16;
        }
        int usable = pcm16.length & ~1;
        int samples = usable / 2;
        byte[] out = new byte[usable];

        int delayLen = Math.max(16, Math.round(sampleRate * 0.0035f)); // ~3.5 ms (84 samples @ 24 kHz)
        float[] delayBuf = new float[delayLen];
        int delayIdx = 0;
        float lp = 0f;

        boolean isMetallic = eff.equals("metallic_bass") || eff.equals("optimus")
                || eff.equals("megatron") || eff.equals("metallic") || eff.equals("robot");
        boolean isDeepBass = eff.equals("deep_bass") || eff.equals("bass");
        boolean isRadio = eff.equals("radio") || eff.equals("cybernetic");

        for (int i = 0; i < samples; i++) {
            int bi = i * 2;
            float x = (short) ((pcm16[bi] & 0xFF) | (pcm16[bi + 1] << 8));
            float y = x;
            if (isMetallic) {
                float delayed = delayBuf[delayIdx];
                delayBuf[delayIdx] = x;
                delayIdx = (delayIdx + 1) % delayLen;
                lp += 0.125f * (x - lp);
                y = x * 0.60f + delayed * 0.45f + lp * 0.65f;
            } else if (isDeepBass) {
                lp += 0.095f * (x - lp);
                y = x * 0.75f + lp * 0.90f;
            } else if (isRadio) {
                float boosted = x * 1.40f;
                y = Math.max(-22000f, Math.min(22000f, boosted));
            }
            int clamped = Math.max(-32768, Math.min(32767, Math.round(y)));
            out[bi] = (byte) (clamped & 0xFF);
            out[bi + 1] = (byte) ((clamped >> 8) & 0xFF);
        }
        return out;
    }

    /**
     * Click-free streaming DSP processor preserving delay/filter state across
     * chunk boundaries — exact Java parity with PC core/live/audio_pipeline.py StatefulAudioDSP.
     */
    public static final class StreamingProcessor {
        private final String eff;
        private final boolean isMetallic;
        private final boolean isDeepBass;
        private final boolean isRadio;
        private final float[] delayBuf;
        private int delayIdx = 0;
        private float lp = 0f;
        private byte carry = 0;
        private boolean hasCarry = false;

        public StreamingProcessor(int sampleRate, String effect) {
            this.eff = effect == null ? "none" : effect.trim().toLowerCase(Locale.ROOT);
            this.isMetallic = eff.equals("metallic_bass") || eff.equals("optimus")
                    || eff.equals("megatron") || eff.equals("metallic") || eff.equals("robot");
            this.isDeepBass = eff.equals("deep_bass") || eff.equals("bass");
            this.isRadio = eff.equals("radio") || eff.equals("cybernetic");
            int delayLen = Math.max(16, Math.round(Math.max(8000, sampleRate) * 0.0035f));
            this.delayBuf = new float[delayLen];
        }

        public byte[] process(byte[] raw, int length) {
            if (raw == null || length <= 0) {
                return new byte[0];
            }
            byte[] aligned;
            if (hasCarry) {
                aligned = new byte[length + 1];
                aligned[0] = carry;
                System.arraycopy(raw, 0, aligned, 1, length);
                hasCarry = false;
            } else {
                aligned = new byte[length];
                System.arraycopy(raw, 0, aligned, 0, length);
            }
            int usable = aligned.length & ~1;
            if (usable < aligned.length) {
                carry = aligned[usable];
                hasCarry = true;
            }
            if (usable <= 0 || eff.equals("none") || eff.isEmpty()
                    || (!isMetallic && !isDeepBass && !isRadio)) {
                if (usable == aligned.length) {
                    return aligned;
                }
                byte[] trimmed = new byte[usable];
                System.arraycopy(aligned, 0, trimmed, 0, usable);
                return trimmed;
            }
            int samples = usable / 2;
            byte[] out = new byte[usable];
            int delayLen = delayBuf.length;
            for (int i = 0; i < samples; i++) {
                int bi = i * 2;
                float x = (short) ((aligned[bi] & 0xFF) | (aligned[bi + 1] << 8));
                float y = x;
                if (isMetallic) {
                    float delayed = delayBuf[delayIdx];
                    delayBuf[delayIdx] = x;
                    delayIdx = (delayIdx + 1) % delayLen;
                    lp += 0.125f * (x - lp);
                    y = x * 0.60f + delayed * 0.45f + lp * 0.65f;
                } else if (isDeepBass) {
                    lp += 0.095f * (x - lp);
                    y = x * 0.75f + lp * 0.90f;
                } else if (isRadio) {
                    y = Math.max(-22000f, Math.min(22000f, x * 1.40f));
                }
                int clamped = Math.max(-32768, Math.min(32767, Math.round(y)));
                out[bi] = (byte) (clamped & 0xFF);
                out[bi + 1] = (byte) ((clamped >> 8) & 0xFF);
            }
            return out;
        }
    }
}
