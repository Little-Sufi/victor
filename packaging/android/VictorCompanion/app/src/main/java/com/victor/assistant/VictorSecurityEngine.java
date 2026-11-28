package com.victor.assistant;

import android.app.KeyguardManager;
import android.content.Context;
import android.provider.Settings;

import org.json.JSONObject;

/**
 * Defensive Android device security posture auditor.
 */
public final class VictorSecurityEngine {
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
}
