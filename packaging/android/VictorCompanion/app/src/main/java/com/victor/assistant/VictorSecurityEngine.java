package com.victor.assistant;

import android.app.KeyguardManager;
import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.provider.Settings;

import org.json.JSONArray;
import org.json.JSONObject;

import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URL;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * Real Android device posture auditor, TCP port scanner & HTTP security header inspector.
 */
public final class VictorSecurityEngine {
    private static final int[] DEFAULT_PORTS = {
            21, 22, 23, 25, 53, 80, 110, 143, 443, 445, 554, 3306, 3389, 5432, 6379, 8000, 8080, 8443, 8775, 11434
    };

    private VictorSecurityEngine() {
    }

    public static String generatePostureReport(Context ctx) {
        try {
            int score = 100;
            KeyguardManager km = (KeyguardManager) ctx.getSystemService(Context.KEYGUARD_SERVICE);
            boolean deviceSecure = km != null && km.isDeviceSecure();
            if (!deviceSecure) {
                score -= 25;
            }
            boolean adbEnabled = Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.ADB_ENABLED, 0) == 1;
            if (adbEnabled) {
                score -= 10;
            }
            boolean accActive = VictorAccessibilityService.getInstance() != null;
            boolean notifActive = VictorNotificationService.getInstance() != null;
            boolean overlayGranted = Settings.canDrawOverlays(ctx);

            JSONObject report = new JSONObject();
            report.put("posture_score", Math.max(0, score));
            report.put("lock_screen_secure", deviceSecure);
            report.put("adb_debugging_enabled", adbEnabled);
            report.put("accessibility_service", accActive);
            report.put("notification_listener", notifActive);
            report.put("overlay_permission", overlayGranted);
            report.put("telemetry", VictorAssistantCore.getTelemetry(ctx));
            return "VICTOR Security Posture Score: " + score + "/100\n" + report.toString(2);
        } catch (Exception e) {
            return "Security audit error: " + e.getMessage();
        }
    }

    public static String scanTarget(String rawTarget) {
        String clean = rawTarget == null ? "" : rawTarget.trim();
        if (clean.isEmpty()) {
            clean = "127.0.0.1";
        }
        String lower = clean.toLowerCase(Locale.ROOT);
        if (lower.startsWith("http://") || lower.startsWith("https://")) {
            return auditHttpTarget(clean);
        }
        String host = clean.replaceAll("/.*$", "");
        List<Integer> openPorts = new ArrayList<>();
        String resolvedIp = host;
        try {
            resolvedIp = InetAddress.getByName(host).getHostAddress();
        } catch (Exception ignored) {
        }
        for (int port : DEFAULT_PORTS) {
            try (Socket s = new Socket()) {
                s.connect(new InetSocketAddress(host, port), 450);
                openPorts.add(port);
            } catch (Exception ignored) {
            }
        }
        return "TCP Port Scan: " + host + " (" + resolvedIp + ")\n"
                + "• Probed Ports: " + DEFAULT_PORTS.length + "\n"
                + "• Open Ports: " + (openPorts.isEmpty() ? "None responding within 450ms" : openPorts.toString());
    }

    public static String auditHttpTarget(String rawUrl) {
        try {
            URL url = new URL(rawUrl);
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setConnectTimeout(5000);
            conn.setReadTimeout(7000);
            conn.setInstanceFollowRedirects(false);
            int code = conn.getResponseCode();
            StringBuilder sb = new StringBuilder("HTTP Security Audit: " + rawUrl + " (HTTP " + code + ")\n");
            String[] importantHeaders = {
                    "Server", "Strict-Transport-Security", "Content-Security-Policy",
                    "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy"
            };
            for (String h : importantHeaders) {
                String val = conn.getHeaderField(h);
                sb.append("• ").append(h).append(": ").append(val != null ? val : "MISSING").append("\n");
            }
            return sb.toString().trim();
        } catch (Exception e) {
            return "HTTP Security Audit failed for " + rawUrl + ": " + e.getMessage();
        }
    }

    public static String auditInstalledApps(Context ctx) {
        PackageManager pm = ctx.getPackageManager();
        JSONArray thirdParty = new JSONArray();
        int systemCount = 0;
        for (ApplicationInfo app : pm.getInstalledApplications(0)) {
            boolean isSys = (app.flags & ApplicationInfo.FLAG_SYSTEM) != 0;
            if (isSys) {
                systemCount++;
            } else {
                thirdParty.put(pm.getApplicationLabel(app) + " (" + app.packageName + ")");
            }
        }
        return "Installed Package Inventory:\n"
                + "• User-installed apps: " + thirdParty.length() + "\n"
                + "• System packages: " + systemCount + "\n"
                + "• Sample: " + (thirdParty.length() > 0 ? thirdParty.toString() : "[]");
    }
}
