package com.victor.assistant;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

/**
 * Authenticated Bidirectional Link Client connecting Android VICTOR to PC VICTOR.
 * Supports 6-digit Security Code pairing, shared AI execution, and AI data exchange.
 */
public final class VictorPcLinkClient {
    public static final String KEY_PC_LINK_URL = "pc_link_url";
    public static final String KEY_PC_TOKEN = "pc_link_session_token";
    public static final String KEY_PC_HOST = "pc_link_hostname";
    public static final String KEY_DEVICE_ID = "victor_android_device_id";
    public static final String KEY_ACCOUNT_EMAIL = "victor_account_email";

    private VictorPcLinkClient() {
    }

    public static boolean isPaired(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String url = prefs.getString(KEY_PC_LINK_URL, "").trim();
        String tok = prefs.getString(KEY_PC_TOKEN, "").trim();
        return !url.isEmpty() && !tok.isEmpty();
    }

    public static String getPairedLabel(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        if (!isPaired(ctx)) {
            return "NOT PAIRED";
        }
        return prefs.getString(KEY_PC_HOST, "PC") + " · PAIRED";
    }

    private static String getOrCreateDeviceId(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String id = prefs.getString(KEY_DEVICE_ID, "");
        if (id.isEmpty()) {
            id = "android_" + UUID.randomUUID().toString().substring(0, 8);
            prefs.edit().putString(KEY_DEVICE_ID, id).apply();
        }
        return id;
    }

    public static String pairWithPc(Context ctx, String pcUrl, String securityCode, String email) {
        String cleanUrl = (pcUrl == null ? "" : pcUrl.trim()).replaceAll("/+$", "");
        if (!cleanUrl.startsWith("http://") && !cleanUrl.startsWith("https://")) {
            cleanUrl = "http://" + cleanUrl;
        }
        try {
            JSONObject body = new JSONObject()
                    .put("code", securityCode == null ? "" : securityCode.trim())
                    .put("device_name", Build.MANUFACTURER + " " + Build.MODEL)
                    .put("device_id", getOrCreateDeviceId(ctx))
                    .put("account_email", email == null ? "" : email.trim());
            JSONObject resp = postJson(cleanUrl + "/api/pair", "", body, 6000);
            if (resp.optBoolean("paired", false)) {
                String token = resp.optString("session_token", "");
                String host = resp.optString("pc_hostname", "Desktop PC");
                SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
                prefs.edit()
                        .putString(KEY_PC_LINK_URL, cleanUrl)
                        .putString(KEY_PC_TOKEN, token)
                        .putString(KEY_PC_HOST, host)
                        .putString(KEY_ACCOUNT_EMAIL, email == null ? "" : email.trim())
                        .apply();
                return "Paired cleanly with PC VICTOR (" + host + " / " + resp.optString("pc_os", "") + ").";
            }
            return "Pairing rejected: " + resp.optString("error", "Invalid security code");
        } catch (Exception e) {
            return "PC Pairing connection failed (" + cleanUrl + "): " + e.getMessage();
        }
    }

    public static String askPcVictor(Context ctx, String prompt) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String url = prefs.getString(KEY_PC_LINK_URL, "").trim();
        String tok = prefs.getString(KEY_PC_TOKEN, "").trim();
        if (url.isEmpty() || tok.isEmpty()) {
            return "PC VICTOR not paired yet. Tap SYSTEM / KEYS -> Pair with PC VICTOR using your PC 6-digit security code.";
        }
        try {
            JSONObject resp = postJson(url + "/api/chat", tok, new JSONObject().put("prompt", prompt), 45000);
            if (resp.has("reply")) {
                return resp.optString("reply", "");
            }
            return "PC VICTOR error: " + resp.optString("error", resp.toString());
        } catch (Exception e) {
            return "PC VICTOR relay error: " + e.getMessage();
        }
    }

    public static String execOnPc(Context ctx, String command) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String url = prefs.getString(KEY_PC_LINK_URL, "").trim();
        String tok = prefs.getString(KEY_PC_TOKEN, "").trim();
        if (url.isEmpty() || tok.isEmpty()) {
            return "PC VICTOR not paired yet. Tap SYSTEM / KEYS -> Pair with PC VICTOR first.";
        }
        try {
            JSONObject resp = postJson(url + "/api/pc/exec", tok,
                    new JSONObject().put("action", "shell").put("params", new JSONObject().put("command", command)),
                    30000);
            String out = resp.optString("stdout", "");
            String err = resp.optString("stderr", "");
            if (out.isEmpty() && err.isEmpty()) {
                return "PC command finished (exit " + resp.optInt("returncode", 0) + ").";
            }
            return (out + (err.isEmpty() ? "" : "\n[stderr] " + err)).trim();
        } catch (Exception e) {
            return "PC command error: " + e.getMessage();
        }
    }

    public static String sendDataToPc(Context ctx, String title, String content) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String url = prefs.getString(KEY_PC_LINK_URL, "").trim();
        String tok = prefs.getString(KEY_PC_TOKEN, "").trim();
        if (url.isEmpty() || tok.isEmpty()) {
            return "PC VICTOR not paired yet.";
        }
        try {
            JSONObject body = new JSONObject()
                    .put("sender", Build.MODEL)
                    .put("kind", "ai_drop")
                    .put("title", title)
                    .put("content", content);
            JSONObject resp = postJson(url + "/api/transfer/send", tok, body, 8000);
            return resp.optBoolean("ok", false) ? "Transferred '" + title + "' to PC VICTOR." : resp.toString();
        } catch (Exception e) {
            return "Transfer error: " + e.getMessage();
        }
    }

    public static String fetchInboxFromPc(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String url = prefs.getString(KEY_PC_LINK_URL, "").trim();
        String tok = prefs.getString(KEY_PC_TOKEN, "").trim();
        if (url.isEmpty() || tok.isEmpty()) {
            return "PC VICTOR not paired yet.";
        }
        try {
            JSONObject resp = getJson(url + "/api/transfer/inbox", tok, 8000);
            JSONArray arr = resp.optJSONArray("transfers");
            if (arr == null || arr.length() == 0) {
                return "PC Data Exchange inbox is empty.";
            }
            StringBuilder sb = new StringBuilder("PC Data Exchange (" + arr.length() + " items):\n");
            for (int i = Math.max(0, arr.length() - 5); i < arr.length(); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o != null) {
                    sb.append("• [").append(o.optString("sender")).append("] ")
                      .append(o.optString("title")).append(": ")
                      .append(o.optString("content")).append("\n");
                }
            }
            return sb.toString().trim();
        } catch (Exception e) {
            return "Inbox read error: " + e.getMessage();
        }
    }

    public static JSONArray syncTelemetryAndPoll(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String url = prefs.getString(KEY_PC_LINK_URL, "").trim();
        String tok = prefs.getString(KEY_PC_TOKEN, "").trim();
        if (url.isEmpty() || tok.isEmpty()) {
            return new JSONArray();
        }
        try {
            JSONObject payload = new JSONObject()
                    .put("telemetry", VictorAssistantCore.getTelemetry(ctx))
                    .put("notifications_count", VictorNotificationService.getRecentArray().length());
            JSONObject resp = postJson(url + "/api/sync/telemetry", tok, payload, 5000);
            JSONArray tasks = resp.optJSONArray("pending_mobile_tasks");
            return tasks != null ? tasks : new JSONArray();
        } catch (Exception ignored) {
            return new JSONArray();
        }
    }

    private static JSONObject getJson(String targetUrl, String token, int timeoutMs) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(targetUrl).openConnection();
        conn.setRequestMethod("GET");
        if (token != null && !token.isEmpty()) {
            conn.setRequestProperty("X-Victor-Token", token);
        }
        conn.setConnectTimeout(timeoutMs);
        conn.setReadTimeout(timeoutMs);
        int code = conn.getResponseCode();
        BufferedReader br = new BufferedReader(new InputStreamReader(
                code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream(), StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String ln;
        while ((ln = br.readLine()) != null) {
            sb.append(ln);
        }
        return new JSONObject(sb.toString());
    }

    private static JSONObject postJson(String targetUrl, String token, JSONObject body, int timeoutMs) throws Exception {
        HttpURLConnection conn = (HttpURLConnection) new URL(targetUrl).openConnection();
        conn.setRequestMethod("POST");
        conn.setRequestProperty("Content-Type", "application/json");
        if (token != null && !token.isEmpty()) {
            conn.setRequestProperty("X-Victor-Token", token);
        }
        conn.setConnectTimeout(timeoutMs);
        conn.setReadTimeout(timeoutMs);
        conn.setDoOutput(true);
        try (OutputStream os = conn.getOutputStream()) {
            os.write(body.toString().getBytes(StandardCharsets.UTF_8));
        }
        int code = conn.getResponseCode();
        BufferedReader br = new BufferedReader(new InputStreamReader(
                code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream(), StandardCharsets.UTF_8));
        StringBuilder sb = new StringBuilder();
        String ln;
        while ((ln = br.readLine()) != null) {
            sb.append(ln);
        }
        return new JSONObject(sb.toString());
    }
}
