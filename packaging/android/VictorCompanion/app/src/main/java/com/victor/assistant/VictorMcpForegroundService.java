package com.victor.assistant;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.net.Uri;
import android.os.IBinder;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * Localhost-pinned HTTP/MCP Server for Android (Aster & VICTOR PC bridge compatible).
 */
public class VictorMcpForegroundService extends Service {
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
                .setContentText("Android System MCP listening on 127.0.0.1:8080")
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
                new Thread(() -> handleClient(client)).start();
            }
        } catch (Exception ignored) {
        }
    }

    private void handleClient(Socket sock) {
        try (Socket s = sock) {
            BufferedReader reader = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8));
            String reqLine = reader.readLine();
            if (reqLine == null) {
                return;
            }
            String[] parts = reqLine.split(" ");
            String rawTarget = parts.length >= 2 ? parts[1] : "/";
            Uri uri = Uri.parse("http://127.0.0.1:8080" + rawTarget);
            String path = uri.getPath() != null ? uri.getPath() : "/";

            String payload;
            switch (path) {
                case "/telemetry":
                case "/status":
                    payload = VictorAssistantCore.getTelemetry(this).toString();
                    break;
                case "/notifications":
                    payload = new JSONObject()
                            .put("status", "ok")
                            .put("notifications", VictorNotificationService.getRecentArray())
                            .toString();
                    break;
                case "/autopilot":
                    payload = new JSONObject()
                            .put("status", "ok")
                            .put("enabled", VictorMobileAutopilot.isEnabled(this))
                            .put("digest", VictorMobileAutopilot.getLastDigest())
                            .put("triage", VictorMobileAutopilot.getRecentTriageArray())
                            .toString();
                    break;
                case "/apps":
                    payload = new JSONObject()
                            .put("status", "ok")
                            .put("apps", VictorAssistantCore.listInstalledApps(this))
                            .toString();
                    break;
                case "/security":
                    payload = new JSONObject()
                            .put("status", "ok")
                            .put("report", VictorSecurityEngine.generatePostureReport(this))
                            .toString();
                    break;
                case "/ui/tree":
                    VictorAccessibilityService accTree = VictorAccessibilityService.getInstance();
                    payload = accTree != null ? accTree.dumpUiTreeJson() : "{\"status\":\"accessibility_inactive\"}";
                    break;
                case "/ui/tap": {
                    VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                    String xStr = uri.getQueryParameter("x");
                    String yStr = uri.getQueryParameter("y");
                    if (acc == null || xStr == null || yStr == null) {
                        payload = "{\"status\":\"error\",\"message\":\"Accessibility inactive or missing x/y\"}";
                    } else {
                        boolean ok = acc.tapAt(Float.parseFloat(xStr), Float.parseFloat(yStr));
                        payload = new JSONObject().put("status", ok ? "ok" : "error").toString();
                    }
                    break;
                }
                case "/ui/global": {
                    VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                    String act = uri.getQueryParameter("action");
                    boolean ok = acc != null && acc.triggerGlobal(act);
                    payload = new JSONObject().put("status", ok ? "ok" : "error").toString();
                    break;
                }
                case "/flashlight": {
                    boolean on = !"0".equals(uri.getQueryParameter("on"));
                    payload = new JSONObject().put("result", VictorAssistantCore.setFlashlight(this, on)).toString();
                    break;
                }
                case "/command": {
                    String q = uri.getQueryParameter("q");
                    payload = new JSONObject().put("result", VictorAssistantCore.executeNaturalCommand(this, q)).toString();
                    break;
                }
                default:
                    payload = new JSONObject()
                            .put("service", "VICTOR Android Assistant MCP")
                            .put("status", "online")
                            .put("endpoints", new String[]{"/status", "/telemetry", "/notifications", "/autopilot", "/apps", "/security", "/ui/tree", "/ui/tap", "/ui/global", "/flashlight", "/command"})
                            .toString();
                    break;
            }
            byte[] bodyBytes = payload.getBytes(StandardCharsets.UTF_8);
            String headers = "HTTP/1.1 200 OK\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: "
                    + bodyBytes.length + "\r\nConnection: close\r\n\r\n";
            s.getOutputStream().write(headers.getBytes(StandardCharsets.US_ASCII));
            s.getOutputStream().write(bodyBytes);
        } catch (Exception ignored) {
        }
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
