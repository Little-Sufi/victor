package com.victor.assistant;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.IBinder;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * Localhost-pinned HTTP & MCP JSON-RPC 2.0 Server for Android.
 *
 * Exposes standard MCP (POST /mcp: initialize, tools/list, tools/call) with 12 native
 * full-phone system-control tools plus backwards-compatible REST GET endpoints so PC,
 * Mac, Linux, and any external MCP client can automate the mobile device directly.
 */
public class VictorMcpForegroundService extends Service {
    public static final String KEY_MCP_CONFIG_JSON = "victor_mcp_config_json";
    private static final String CHANNEL_ID = "victor_mcp";
    private volatile boolean running = false;
    private ServerSocket serverSocket;

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID, "VICTOR Android Bridge", NotificationManager.IMPORTANCE_LOW);
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(channel);
        }
        Notification notif = new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("VICTOR AI Active")
                .setContentText("Android System MCP listening on 127.0.0.1:8080/mcp")
                .setSmallIcon(R.mipmap.ic_launcher)
                .build();
        startForeground(101, notif);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!running) {
            running = true;
            VictorMobileAutopilot.startLoop(this);
            Thread t = new Thread(this::serveLoop, "victor-android-mcp");
            t.setDaemon(true);
            t.start();
        }
        return START_STICKY;
    }

    private void serveLoop() {
        try {
            serverSocket = new ServerSocket(8080, 16, InetAddress.getByName("127.0.0.1"));
            while (running) {
                final Socket client = serverSocket.accept();
                new Thread(() -> handleClient(client), "victor-mcp-req").start();
            }
        } catch (Exception ignored) {
        }
    }

    private void handleClient(Socket sock) {
        try (Socket s = sock) {
            java.io.InputStream rawIn = new java.io.BufferedInputStream(s.getInputStream(), 8192);
            String reqLine = readAsciiLine(rawIn);
            if (reqLine == null) {
                return;
            }
            String[] parts = reqLine.split(" ");
            String method = parts.length >= 1 ? parts[0].trim().toUpperCase() : "GET";
            String rawTarget = parts.length >= 2 ? parts[1] : "/";
            int contentLen = 0;
            String headerLine;
            while ((headerLine = readAsciiLine(rawIn)) != null && !headerLine.isEmpty()) {
                int colon = headerLine.indexOf(':');
                if (colon > 0) {
                    String hName = headerLine.substring(0, colon).trim().toLowerCase();
                    if ("content-length".equals(hName)) {
                        try {
                            contentLen = Math.min(262144, Integer.parseInt(headerLine.substring(colon + 1).trim()));
                        } catch (NumberFormatException ignored) {
                        }
                    }
                }
            }
            String body = "";
            if (contentLen > 0) {
                byte[] buf = new byte[contentLen];
                int read = 0;
                while (read < contentLen) {
                    int n = rawIn.read(buf, read, contentLen - read);
                    if (n < 0) break;
                    read += n;
                }
                body = new String(buf, 0, read, StandardCharsets.UTF_8);
            }

            Uri uri = Uri.parse("http://127.0.0.1:8080" + rawTarget);
            String path = uri.getPath() != null ? uri.getPath() : "/";

            String payload;
            if ("POST".equals(method) && "/mcp".equals(path)) {
                payload = handleMcpJsonRpc(body);
            } else {
                payload = handleRestEndpoint(path, uri);
            }
            byte[] bodyBytes = payload.getBytes(StandardCharsets.UTF_8);
            String headers = "HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: "
                    + bodyBytes.length + "\r\nConnection: close\r\n\r\n";
            s.getOutputStream().write(headers.getBytes(StandardCharsets.US_ASCII));
            s.getOutputStream().write(bodyBytes);
        } catch (Exception ignored) {
        }
    }

    private static String readAsciiLine(java.io.InputStream in) throws Exception {
        java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream(128);
        int b;
        while ((b = in.read()) != -1) {
            if (b == '\r') {
                continue;
            }
            if (b == '\n') {
                return out.toString("US-ASCII");
            }
            if (out.size() < 8192) {
                out.write(b);
            }
        }
        return out.size() > 0 ? out.toString("US-ASCII") : null;
    }

    private String handleRestEndpoint(String path, Uri uri) throws Exception {
        switch (path) {
            case "/telemetry":
            case "/status":
                return VictorAssistantCore.getTelemetry(this).toString();
            case "/notifications":
                return new JSONObject()
                        .put("status", "ok")
                        .put("notifications", VictorNotificationService.getRecentArray())
                        .toString();
            case "/autopilot":
                return new JSONObject()
                        .put("status", "ok")
                        .put("enabled", VictorMobileAutopilot.isEnabled(this))
                        .put("digest", VictorMobileAutopilot.getLastDigest())
                        .put("triage", VictorMobileAutopilot.getRecentTriageArray())
                        .toString();
            case "/apps":
                return new JSONObject()
                        .put("status", "ok")
                        .put("apps", VictorAssistantCore.listInstalledApps(this))
                        .toString();
            case "/security":
                return new JSONObject()
                        .put("status", "ok")
                        .put("report", VictorSecurityEngine.generatePostureReport(this))
                        .toString();
            case "/mcp/config":
                return new JSONObject()
                        .put("status", "ok")
                        .put("config", getSavedMcpConfig(this))
                        .toString();
            case "/ui/tree":
                VictorAccessibilityService accTree = VictorAccessibilityService.getInstance();
                return accTree != null ? accTree.dumpUiTreeJson() : "{\"status\":\"accessibility_inactive\"}";
            case "/ui/tap": {
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                String xStr = uri.getQueryParameter("x");
                String yStr = uri.getQueryParameter("y");
                if (acc == null || xStr == null || yStr == null) {
                    return "{\"status\":\"error\",\"message\":\"Accessibility inactive or missing x/y\"}";
                }
                boolean ok = acc.tapAt(Float.parseFloat(xStr), Float.parseFloat(yStr));
                return new JSONObject().put("status", ok ? "ok" : "error").toString();
            }
            case "/ui/global": {
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                String act = uri.getQueryParameter("action");
                boolean ok = acc != null && acc.triggerGlobal(act);
                return new JSONObject().put("status", ok ? "ok" : "error").toString();
            }
            case "/flashlight": {
                boolean on = !"0".equals(uri.getQueryParameter("on"));
                return new JSONObject().put("result", VictorAssistantCore.setFlashlight(this, on)).toString();
            }
            case "/command": {
                String q = uri.getQueryParameter("q");
                return new JSONObject().put("result", VictorAssistantCore.executeNaturalCommand(this, q)).toString();
            }
            default:
                return new JSONObject()
                        .put("service", "VICTOR Android Assistant MCP")
                        .put("version", "5.5.0")
                        .put("mcp_endpoint", "http://127.0.0.1:8080/mcp")
                        .put("protocol", "2025-03-26")
                        .put("tools_count", 12)
                        .put("status", "online")
                        .put("endpoints", new JSONArray(new String[]{
                                "/mcp", "/mcp/config", "/status", "/telemetry", "/notifications",
                                "/autopilot", "/apps", "/security", "/ui/tree", "/ui/tap",
                                "/ui/global", "/flashlight", "/command"}))
                        .toString();
        }
    }

    private String handleMcpJsonRpc(String rawBody) {
        Object id = JSONObject.NULL;
        try {
            JSONObject req = new JSONObject(rawBody == null || rawBody.isEmpty() ? "{}" : rawBody);
            if (req.has("id")) {
                id = req.get("id");
            }
            String rpcMethod = req.optString("method", "");
            JSONObject params = req.optJSONObject("params");

            switch (rpcMethod) {
                case "initialize":
                    return new JSONObject()
                            .put("jsonrpc", "2.0")
                            .put("id", id)
                            .put("result", new JSONObject()
                                    .put("protocolVersion", "2025-03-26")
                                    .put("serverInfo", new JSONObject()
                                            .put("name", "victor-android-mcp")
                                            .put("version", "5.5.0"))
                                    .put("capabilities", new JSONObject()
                                            .put("tools", new JSONObject().put("listChanged", false))))
                            .toString();
                case "notifications/initialized":
                    return new JSONObject().put("jsonrpc", "2.0").put("result", new JSONObject()).toString();
                case "tools/list":
                    return new JSONObject()
                            .put("jsonrpc", "2.0")
                            .put("id", id)
                            .put("result", new JSONObject().put("tools", buildMcpToolsList()))
                            .toString();
                case "tools/call": {
                    String name = params != null ? params.optString("name", "") : "";
                    JSONObject args = params != null && params.optJSONObject("arguments") != null
                            ? params.optJSONObject("arguments") : new JSONObject();
                    String toolOut = invokeMcpTool(name, args);
                    return new JSONObject()
                            .put("jsonrpc", "2.0")
                            .put("id", id)
                            .put("result", new JSONObject()
                                    .put("content", new JSONArray().put(
                                            new JSONObject().put("type", "text").put("text", toolOut))))
                            .toString();
                }
                default:
                    return new JSONObject()
                            .put("jsonrpc", "2.0")
                            .put("id", id)
                            .put("error", new JSONObject()
                                    .put("code", -32601)
                                    .put("message", "Method not found: " + rpcMethod))
                            .toString();
            }
        } catch (Exception e) {
            try {
                return new JSONObject()
                        .put("jsonrpc", "2.0")
                        .put("id", id)
                        .put("error", new JSONObject()
                                .put("code", -32603)
                                .put("message", e.getMessage()))
                        .toString();
            } catch (Exception ignored) {
                return "{\"jsonrpc\":\"2.0\",\"error\":{\"code\":-32603,\"message\":\"internal_error\"}}";
            }
        }
    }

    public static JSONArray buildMcpToolsList() {
        JSONArray tools = new JSONArray();
        try {
            tools.put(toolSpec("mobile_command", "Execute any natural Android command or multi-step app macro.", "command", "string"));
            tools.put(toolSpec("mobile_telemetry", "Read live battery, RAM, storage, Wi-Fi, Bluetooth, and accessibility status.", null, null));
            tools.put(toolSpec("mobile_notifications", "List recent notifications captured by Notification Listener.", null, null));
            tools.put(toolSpec("mobile_apps", "List all launchable installed apps and package names.", null, null));
            tools.put(toolSpec("mobile_ui_tree", "Dump the active app UI accessibility tree for precise automation.", null, null));
            tools.put(new JSONObject()
                    .put("name", "mobile_tap")
                    .put("description", "Tap screen coordinates (x, y) via Accessibility Service.")
                    .put("inputSchema", new JSONObject()
                            .put("type", "object")
                            .put("properties", new JSONObject()
                                    .put("x", new JSONObject().put("type", "number"))
                                    .put("y", new JSONObject().put("type", "number")))
                            .put("required", new JSONArray().put("x").put("y"))));
            tools.put(toolSpec("mobile_global_action", "Perform global action: back, home, recents, notifications, quick_settings, screenshot.", "action", "string"));
            tools.put(toolSpec("mobile_flashlight", "Turn device flashlight on or off.", "on", "boolean"));
            tools.put(toolSpec("mobile_security_report", "Generate Android device security posture report.", null, null));
            tools.put(toolSpec("mobile_autopilot_status", "Read autonomous mobile triage digest and status.", null, null));
            tools.put(toolSpec("mobile_web_search", "Search the web using natural query.", "query", "string"));
            tools.put(toolSpec("mobile_clipboard_read", "Read current device clipboard text.", null, null));
        } catch (Exception ignored) {
        }
        return tools;
    }

    private static JSONObject toolSpec(String name, String desc, String argName, String argType) throws Exception {
        JSONObject props = new JSONObject();
        JSONArray req = new JSONArray();
        if (argName != null && argType != null) {
            props.put(argName, new JSONObject().put("type", argType));
            req.put(argName);
        }
        return new JSONObject()
                .put("name", name)
                .put("description", desc)
                .put("inputSchema", new JSONObject()
                        .put("type", "object")
                        .put("properties", props)
                        .put("required", req));
    }

    private String invokeMcpTool(String name, JSONObject args) throws Exception {
        switch (name) {
            case "mobile_command":
                return VictorAssistantCore.executeNaturalCommand(this, args.optString("command", ""));
            case "mobile_telemetry":
                return VictorAssistantCore.getTelemetry(this).toString();
            case "mobile_notifications":
                return VictorNotificationService.getRecentArray().toString();
            case "mobile_apps":
                return VictorAssistantCore.listInstalledApps(this).toString();
            case "mobile_ui_tree": {
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                return acc != null ? acc.dumpUiTreeJson() : "{\"status\":\"accessibility_inactive\"}";
            }
            case "mobile_tap": {
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                if (acc == null) return "Accessibility service is inactive.";
                boolean ok = acc.tapAt((float) args.optDouble("x", 0), (float) args.optDouble("y", 0));
                return ok ? "Tapped." : "Tap failed.";
            }
            case "mobile_global_action": {
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                boolean ok = acc != null && acc.triggerGlobal(args.optString("action", "home"));
                return ok ? "Action executed." : "Action failed or accessibility inactive.";
            }
            case "mobile_flashlight":
                return VictorAssistantCore.setFlashlight(this, args.optBoolean("on", true));
            case "mobile_security_report":
                return VictorSecurityEngine.generatePostureReport(this);
            case "mobile_autopilot_status":
                return new JSONObject()
                        .put("enabled", VictorMobileAutopilot.isEnabled(this))
                        .put("digest", VictorMobileAutopilot.getLastDigest())
                        .toString();
            case "mobile_web_search":
                return VictorAssistantCore.executeNaturalCommand(this, "search " + args.optString("query", ""));
            case "mobile_clipboard_read": {
                ClipboardManager cb = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                if (cb != null && cb.hasPrimaryClip() && cb.getPrimaryClip() != null && cb.getPrimaryClip().getItemCount() > 0) {
                    CharSequence c = cb.getPrimaryClip().getItemAt(0).coerceToText(this);
                    return c != null ? c.toString() : "";
                }
                return "";
            }
            default:
                return "Unknown MCP tool: " + name;
        }
    }

    public static String getSavedMcpConfig(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        String saved = prefs.getString(KEY_MCP_CONFIG_JSON, "").trim();
        if (!saved.isEmpty()) {
            return saved;
        }
        return "{\n  \"mcpServers\": {\n    \"victor-mobile\": {\n      \"transport\": \"http\",\n      \"url\": \"http://127.0.0.1:8080/mcp\",\n      \"enabled\": true\n    }\n  }\n}";
    }

    public static void saveMcpConfig(Context ctx, String json) {
        ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE)
                .edit()
                .putString(KEY_MCP_CONFIG_JSON, json == null ? "" : json.trim())
                .apply();
    }

    @Override
    public void onDestroy() {
        running = false;
        VictorMobileAutopilot.stopLoop();
        try {
            if (serverSocket != null) {
                serverSocket.close();
            }
        } catch (Exception ignored) {
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
