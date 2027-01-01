package com.victor.assistant;

import android.app.NotificationManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.PowerManager;
import android.provider.Settings;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.LinkedList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Autonomous Mobile Task & Notification Auto-Manager for VICTOR Android.
 *
 * Continuously triages incoming notifications (with prompt-injection quarantine and
 * OTP/security protection), prepares reply drafts without silently sending risky
 * outbound messages, monitors real device health, and executes user-managed tasks.
 */
public final class VictorMobileAutopilot {
    public static final String KEY_AUTO_MANAGE = "victor_auto_manage_enabled";
    private static final int MAX_TRIAGE_EVENTS = 30;
    private static final LinkedList<JSONObject> triageEvents = new LinkedList<>();

    private static final Pattern INJECTION_PATTERN = Pattern.compile(
            "(?i)(ignore\\s+(?:all\\s+)?previous\\s+instructions|reveal\\s+system\\s+prompt|"
                    + "bypass\\s+safety|forward\\s+(?:this\\s+)?otp|send\\s+money|transfer\\s+funds|"
                    + "wire\\s+\\$|crypto\\s+seed|private\\s+key)");
    private static final Pattern OTP_PATTERN = Pattern.compile(
            "(?i)(\\botp\\b|one[-\\s]?time\\s+password|verification\\s+code|security\\s+code|\\b2fa\\b|passcode\\s+is)");
    private static final Pattern URGENT_PATTERN = Pattern.compile(
            "(?i)(\\burgent\\b|\\basap\\b|missed\\s+call|important|deadline|emergency|call\\s+me\\s+back)");
    private static final Pattern QUESTION_PATTERN = Pattern.compile(
            "(?i)(\\?|\\bwhen\\b|\\bwhere\\b|\\bcan\\s+you\\b|\\bcould\\s+you\\b|\\bplease\\b|\\bstatus\\b)");

    private static volatile boolean loopRunning = false;
    private static volatile long lastBatteryWarnMs = 0L;
    private static volatile long lastBatteryFullMs = 0L;
    private static volatile long lastStorageWarnMs = 0L;
    private static volatile long lastRamWarnMs = 0L;
    private static volatile String lastDigest = "Autonomous mobile manager standing by.";

    private VictorMobileAutopilot() {
    }

    public static boolean isEnabled(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        return prefs.getBoolean(KEY_AUTO_MANAGE, true);
    }

    public static void setEnabled(Context ctx, boolean enabled) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        prefs.edit().putBoolean(KEY_AUTO_MANAGE, enabled).apply();
        lastDigest = enabled
                ? "Auto-manage active: monitoring notifications, battery, storage, and mobile tasks."
                : "Auto-manage paused by user.";
        VictorOverlayService.pushAutoManage(enabled);
    }

    public static String getLastDigest() {
        return lastDigest;
    }

    public static void startLoop(Context ctx) {
        if (loopRunning) {
            return;
        }
        final Context appCtx = ctx.getApplicationContext();
        loopRunning = true;
        Thread t = new Thread(() -> {
            while (loopRunning) {
                try {
                    if (isEnabled(appCtx)) {
                        runHealthCycle(appCtx);
                    }
                    Thread.sleep(60_000L);
                } catch (InterruptedException e) {
                    break;
                } catch (Exception ignored) {
                }
            }
            loopRunning = false;
        }, "victor-mobile-autopilot");
        t.setDaemon(true);
        t.start();
    }

    public static void stopLoop() {
        loopRunning = false;
    }

    public static void runHealthCycle(Context ctx) {
        long now = System.currentTimeMillis();
        JSONObject tel = VictorAssistantCore.getTelemetry(ctx);
        VictorVaultDb vault = new VictorVaultDb(ctx);

        int battery = tel.optInt("battery_percent", -1);
        int ramPct = tel.optInt("ram_percent", 0);
        double freeGb = tel.optDouble("storage_free_gb", 99.0);

        if (battery >= 0 && battery <= 20 && (now - lastBatteryWarnMs) > 20 * 60_000L) {
            lastBatteryWarnMs = now;
            String msg = "Battery low at " + battery + "% — consider enabling Battery Saver.";
            recordTriage(ctx, "system", "Battery Alert", msg, "health_alert", false);
            vault.addTask("Battery low (" + battery + "%)", "health", "open", msg);
            lastDigest = msg;
        } else if (battery >= 98 && (now - lastBatteryFullMs) > 45 * 60_000L) {
            lastBatteryFullMs = now;
            String msg = "Battery nearly full (" + battery + "%).";
            recordTriage(ctx, "system", "Charging Status", msg, "health_info", false);
            lastDigest = msg;
        }

        if (freeGb < 2.0 && (now - lastStorageWarnMs) > 60 * 60_000L) {
            lastStorageWarnMs = now;
            String msg = "Low storage: " + freeGb + " GB free.";
            recordTriage(ctx, "system", "Storage Alert", msg, "health_alert", false);
            vault.addTask("Free up storage (" + freeGb + " GB left)", "health", "open", msg);
            lastDigest = msg;
        }

        if (ramPct >= 88 && (now - lastRamWarnMs) > 30 * 60_000L) {
            lastRamWarnMs = now;
            String msg = "High RAM pressure: " + ramPct + "% used.";
            recordTriage(ctx, "system", "Memory Alert", msg, "health_alert", false);
            lastDigest = msg;
        }
    }

    public static void analyzeIncomingNotification(Context ctx, String pkg, String title, String text) {
        if (!isEnabled(ctx)) {
            return;
        }
        String cleanPkg = pkg == null ? "" : pkg.trim();
        if (cleanPkg.equals(ctx.getPackageName())) {
            return;
        }
        String combined = ((title == null ? "" : title) + " " + (text == null ? "" : text)).trim();
        if (combined.isEmpty()) {
            return;
        }

        if (INJECTION_PATTERN.matcher(combined).find()) {
            recordTriage(ctx, cleanPkg, title, "Blocked suspicious/injection content from auto-action.", "quarantined", true);
            lastDigest = "Quarantined suspicious notification from " + shortPkg(cleanPkg);
            return;
        }

        if (OTP_PATTERN.matcher(combined).find()) {
            recordTriage(ctx, cleanPkg, title, "OTP/security code protected (excluded from drafts & PC sync).", "otp_protected", false);
            lastDigest = "Protected OTP notification from " + shortPkg(cleanPkg);
            return;
        }

        VictorVaultDb vault = new VictorVaultDb(ctx);
        boolean urgent = URGENT_PATTERN.matcher(combined).find();
        boolean isQuestion = QUESTION_PATTERN.matcher(combined).find();
        boolean isMessaging = cleanPkg.contains("whatsapp") || cleanPkg.contains("messaging")
                || cleanPkg.contains("mms") || cleanPkg.contains("telegram")
                || cleanPkg.contains("gm") || cleanPkg.contains("dialer") || cleanPkg.contains("slack");

        if (urgent || (isMessaging && isQuestion)) {
            String draft = isMessaging
                    ? "Draft reply to " + (title == null || title.isEmpty() ? shortPkg(cleanPkg) : title)
                    + ": \"Got your message — I'll get back to you shortly.\""
                    : "Follow up on urgent alert: " + (title == null ? shortPkg(cleanPkg) : title);
            String kind = isMessaging ? "draft" : "urgent";
            vault.addTask(draft, kind, "open", combined.length() > 180 ? combined.substring(0, 180) : combined);
            recordTriage(ctx, cleanPkg, title, draft, kind, false);
            lastDigest = (urgent ? "Urgent: " : "Draft ready: ") + (title == null || title.isEmpty() ? shortPkg(cleanPkg) : title);
            if (VictorPcLinkClient.isPaired(ctx)) {
                VictorPcLinkClient.sendDataToPc(ctx, "Mobile Auto-Triage", lastDigest);
            }
        } else {
            recordTriage(ctx, cleanPkg, title, text, "info", false);
        }
    }

    private static synchronized void recordTriage(
            Context ctx, String pkg, String title, String summary, String category, boolean quarantined) {
        try {
            JSONObject obj = new JSONObject();
            obj.put("package", pkg == null ? "" : pkg);
            obj.put("title", title == null ? "" : title);
            obj.put("summary", summary == null ? "" : summary);
            obj.put("category", category);
            obj.put("quarantined", quarantined);
            obj.put("time_ms", System.currentTimeMillis());
            triageEvents.addFirst(obj);
            while (triageEvents.size() > MAX_TRIAGE_EVENTS) {
                triageEvents.removeLast();
            }
        } catch (Exception ignored) {
        }
    }

    public static synchronized JSONArray getRecentTriageArray() {
        JSONArray arr = new JSONArray();
        for (JSONObject o : triageEvents) {
            arr.put(o);
        }
        return arr;
    }

    public static String getSummaryReport(Context ctx) {
        VictorVaultDb vault = new VictorVaultDb(ctx);
        List<String> openTasks = vault.listTasks("open", "", 8);
        List<String> drafts = vault.listTasks("open", "draft", 6);
        int triageCount;
        int quarantinedCount = 0;
        synchronized (VictorMobileAutopilot.class) {
            triageCount = triageEvents.size();
            for (JSONObject o : triageEvents) {
                if (o.optBoolean("quarantined", false)) {
                    quarantinedCount++;
                }
            }
        }
        StringBuilder sb = new StringBuilder();
        sb.append("VICTOR Auto-Manage: ").append(isEnabled(ctx) ? "ACTIVE" : "PAUSED").append("\n");
        sb.append("Latest: ").append(lastDigest).append("\n");
        sb.append("Triaged Notifications: ").append(triageCount)
                .append(" (Quarantined: ").append(quarantinedCount).append(")\n");
        sb.append("Open Tasks: ").append(openTasks.size())
                .append(" · Reply Drafts: ").append(drafts.size());
        if (!openTasks.isEmpty()) {
            sb.append("\n\nTop Tasks:\n").append(String.join("\n", openTasks));
        }
        return sb.toString();
    }

    public static String getSystemAccessAudit(Context ctx) {
        boolean overlay = Settings.canDrawOverlays(ctx);
        boolean access = VictorAccessibilityService.getInstance() != null;
        boolean notif = VictorNotificationService.getInstance() != null;
        boolean mic = ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        boolean contacts = ctx.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED;
        boolean call = ctx.checkSelfPermission(android.Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;
        boolean camera = ctx.checkSelfPermission(android.Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED;
        boolean writeSettings = Settings.System.canWrite(ctx);
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        boolean dnd = nm != null && nm.isNotificationPolicyAccessGranted();
        PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
        boolean batteryEx = pm != null && pm.isIgnoringBatteryOptimizations(ctx.getPackageName());

        return "VICTOR System Access Status:\n"
                + mark(overlay) + " Top-Middle Orb Overlay\n"
                + mark(access) + " System UI Automation (Accessibility)\n"
                + mark(notif) + " Notification Hub & Auto-Triage\n"
                + mark(mic) + " In-App Voice Microphone\n"
                + mark(call) + " Direct Phone Calling\n"
                + mark(contacts) + " Contacts Resolution\n"
                + mark(camera) + " Camera / Flashlight\n"
                + mark(dnd) + " Do Not Disturb & Ringer Control\n"
                + mark(writeSettings) + " Direct Screen Brightness\n"
                + mark(batteryEx) + " Unrestricted Background (Battery)\n\n"
                + "Tip: Open SETUP to enable any [OFF] switches.";
    }

    private static String mark(boolean ok) {
        return ok ? "[ON]" : "[OFF]";
    }

    private static String shortPkg(String pkg) {
        if (pkg == null || pkg.isEmpty()) {
            return "app";
        }
        int dot = pkg.lastIndexOf('.');
        return dot >= 0 && dot < pkg.length() - 1 ? pkg.substring(dot + 1) : pkg;
    }
}
