package com.victor.assistant;

import android.app.ActivityManager;
import android.app.NotificationManager;
import android.bluetooth.BluetoothAdapter;
import android.bluetooth.BluetoothManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraManager;
import android.media.AudioManager;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.BatteryManager;
import android.os.Build;
import android.os.Environment;
import android.os.StatFs;
import android.provider.AlarmClock;
import android.provider.CalendarContract;
import android.provider.ContactsContract;
import android.provider.MediaStore;
import android.provider.Settings;
import android.view.KeyEvent;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Full-spectrum VICTOR Android System & Autonomous Feature Router.
 */
public final class VictorAssistantCore {
    public static final String PREFS_NAME = "victor_assistant_prefs";
    public static final String KEY_GEMINI_API_KEY = "gemini_api_key";
    public static final String KEY_PC_BRIDGE_URL = "pc_bridge_url";
    public static final String KEY_AI_PROVIDER = "ai_provider";
    public static final String KEY_AI_ENDPOINT = "ai_endpoint";
    public static final String KEY_AI_API_KEY = "ai_api_key";
    public static final String KEY_AI_MODEL = "ai_model";
    public static final String KEY_DISCOVERED_GEMINI_MODEL = "discovered_gemini_model";
    public static final String KEY_ALWAYS_LISTEN = "victor_always_listen";

    private static final Pattern WAKE_PATTERN = Pattern.compile(
            "^(?:hey\\s+|ok\\s+|okay\\s+|hi\\s+|hello\\s+|yo\\s+)?(?:victor|viktor|vector|vicktor)\\b[,.:!?\\s]*|\\b(?:hey|ok|okay|hi)\\s+(?:victor|viktor|vector|vicktor)\\b",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern DIRECT_CMD_PATTERN = Pattern.compile(
            "^(?:please\\s+)?(?:open|launch|start|close|turn\\s+on|turn\\s+off|enable|disable|toggle|switch\\s+on|switch\\s+off|"
                    + "set\\s+(?:an?\\s+)?(?:alarm|timer|volume|brightness)|alarm|timer|remind\\s+me|call|dial|phone|sms|text|message|send|"
                    + "search|find|play|pause|resume|stop|next|previous|skip|mute|unmute|volume|brightness|flashlight|torch|"
                    + "wifi|wi-fi|bluetooth|dnd|do\\s+not\\s+disturb|hotspot|airplane|scroll|swipe|tap|click|type|write|press|"
                    + "go\\s+back|go\\s+home|take\\s+(?:a\\s+)?screenshot|screenshot|read\\s+notifications|notifications|battery|"
                    + "status|scan|lock\\s+orb|unlock\\s+orb|center\\s+orb|full\\s*screen\\s+orb|big\\s+orb|dashboard|auto\\s+summary|what\\s+time|what's\\s+the\\s+time)\\b",
            Pattern.CASE_INSENSITIVE);

    /**
     * Decides whether spoken input in always-on listening mode is actually directed at VICTOR
     * (wake phrase, active follow-up conversation window, or clear direct device command)
     * so background chatter and conversations with other people are ignored silently.
     */
    public static boolean shouldEngageSpokenInput(String raw, boolean inFollowupWindow) {
        if (raw == null) {
            return false;
        }
        String clean = raw.trim();
        if (clean.length() < 2) {
            return false;
        }
        if (WAKE_PATTERN.matcher(clean).find()) {
            return true;
        }
        if (inFollowupWindow) {
            return true;
        }
        return DIRECT_CMD_PATTERN.matcher(clean).find();
    }

    public static String stripWakePrefix(String raw) {
        if (raw == null) {
            return "";
        }
        String stripped = raw.trim().replaceFirst("^(?:hey\\s+|ok\\s+|okay\\s+|hi\\s+|hello\\s+|yo\\s+)?(?:victor|viktor|vector|vicktor)\\b[,.:!?\\s]*", "").trim();
        return stripped.isEmpty() ? raw.trim() : stripped;
    }

    private VictorAssistantCore() {
    }

    public static final String KEY_USER_STOPPED_VOICE = "victor_user_stopped_voice";

    public static boolean isNetworkAvailable(Context ctx) {
        if (ctx == null) {
            return true;
        }
        try {
            android.net.ConnectivityManager cm =
                    (android.net.ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) {
                return true;
            }
            android.net.Network nw = cm.getActiveNetwork();
            if (nw == null) {
                return false;
            }
            android.net.NetworkCapabilities caps = cm.getNetworkCapabilities(nw);
            return caps != null && caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET);
        } catch (Exception ignored) {
            return true;
        }
    }

    public static String getNetworkTypeLabel(Context ctx) {
        try {
            android.net.ConnectivityManager cm =
                    (android.net.ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return "Unknown";
            android.net.Network nw = cm.getActiveNetwork();
            if (nw == null) return "Offline";
            android.net.NetworkCapabilities caps = cm.getNetworkCapabilities(nw);
            if (caps == null || !caps.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)) {
                return "Offline";
            }
            if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI)) return "Wi-Fi";
            if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR)) return "Cellular";
            if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET)) return "Ethernet";
            if (caps.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) return "VPN";
            return "Online";
        } catch (Exception ignored) {
            return "Unknown";
        }
    }

    public static JSONObject getTelemetry(Context ctx) {
        JSONObject info = new JSONObject();
        try {
            BatteryManager bm = (BatteryManager) ctx.getSystemService(Context.BATTERY_SERVICE);
            int battery = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
            android.content.Intent battIntent = ctx.registerReceiver(null,
                    new android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED));
            boolean charging = false;
            String chargeSrc = "Battery";
            double battTempC = 0.0;
            if (battIntent != null) {
                int st = battIntent.getIntExtra(BatteryManager.EXTRA_STATUS, -1);
                charging = st == BatteryManager.BATTERY_STATUS_CHARGING || st == BatteryManager.BATTERY_STATUS_FULL;
                int plugged = battIntent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0);
                chargeSrc = plugged == BatteryManager.BATTERY_PLUGGED_AC ? "AC"
                        : (plugged == BatteryManager.BATTERY_PLUGGED_USB ? "USB"
                        : (plugged == BatteryManager.BATTERY_PLUGGED_WIRELESS ? "Wireless" : "Battery"));
                int tempTenths = battIntent.getIntExtra(BatteryManager.EXTRA_TEMPERATURE, 0);
                battTempC = Math.round(tempTenths) / 10.0;
            }
            info.put("device", Build.MANUFACTURER + " " + Build.MODEL);
            info.put("android_version", Build.VERSION.RELEASE);
            info.put("sdk_int", Build.VERSION.SDK_INT);
            info.put("security_patch", Build.VERSION.SECURITY_PATCH);
            info.put("battery_percent", battery);
            info.put("charging", charging);
            info.put("charging_source", chargeSrc);
            info.put("battery_temp_c", battTempC);
            info.put("network_type", getNetworkTypeLabel(ctx));
            info.put("network_online", isNetworkAvailable(ctx));

            ActivityManager am = (ActivityManager) ctx.getSystemService(Context.ACTIVITY_SERVICE);
            if (am != null) {
                ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
                am.getMemoryInfo(mi);
                long availMb = mi.availMem / (1024 * 1024);
                long totalMb = Math.max(1L, mi.totalMem / (1024 * 1024));
                long usedMb = Math.max(0L, totalMb - availMb);
                info.put("ram_avail_mb", availMb);
                info.put("ram_total_mb", totalMb);
                info.put("ram_percent", Math.round((usedMb * 100.0) / totalMb));
                info.put("ram_used", String.format(Locale.US, "%.1f GB", usedMb / 1024.0));
                info.put("ram_total", String.format(Locale.US, "%.1f GB", totalMb / 1024.0));
            }

            StatFs stat = new StatFs(Environment.getDataDirectory().getPath());
            double freeGb = Math.round((stat.getAvailableBytes() / (1024.0 * 1024.0 * 1024.0)) * 10.0) / 10.0;
            double totalGb = Math.max(1.0, stat.getTotalBytes() / (1024.0 * 1024.0 * 1024.0));
            info.put("storage_free_gb", freeGb);
            info.put("disk_free", freeGb + " GB free");
            info.put("disk_percent", Math.round(((totalGb - freeGb) * 100.0) / totalGb));

            WifiManager wm = (WifiManager) ctx.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            info.put("wifi_enabled", wm != null && wm.isWifiEnabled());

            BluetoothManager btm = (BluetoothManager) ctx.getSystemService(Context.BLUETOOTH_SERVICE);
            BluetoothAdapter adapter = btm != null ? btm.getAdapter() : null;
            info.put("bluetooth_enabled", adapter != null && adapter.isEnabled());

            AudioManager audioMgr = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (audioMgr != null) {
                int maxVol = Math.max(1, audioMgr.getStreamMaxVolume(AudioManager.STREAM_MUSIC));
                info.put("media_volume_pct", Math.round((audioMgr.getStreamVolume(AudioManager.STREAM_MUSIC) * 100f) / maxVol));
                int rm = audioMgr.getRingerMode();
                info.put("ringer_mode", rm == AudioManager.RINGER_MODE_SILENT ? "Silent"
                        : (rm == AudioManager.RINGER_MODE_VIBRATE ? "Vibrate" : "Normal"));
            }

            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm != null) {
                int filter = nm.getCurrentInterruptionFilter();
                info.put("dnd_active", filter != NotificationManager.INTERRUPTION_FILTER_ALL
                        && filter != NotificationManager.INTERRUPTION_FILTER_UNKNOWN);
            }

            android.os.PowerManager pm = (android.os.PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            if (pm != null) {
                info.put("power_save", pm.isPowerSaveMode());
                info.put("screen_on", pm.isInteractive());
            }

            try {
                int bright = Settings.System.getInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, 128);
                int bMode = Settings.System.getInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, 0);
                int timeoutMs = Settings.System.getInt(ctx.getContentResolver(), Settings.System.SCREEN_OFF_TIMEOUT, 60000);
                int rot = Settings.System.getInt(ctx.getContentResolver(), Settings.System.ACCELEROMETER_ROTATION, 0);
                int air = Settings.Global.getInt(ctx.getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0);
                info.put("brightness_pct", Math.round((bright * 100f) / 255f));
                info.put("auto_brightness", bMode == Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC);
                info.put("screen_timeout_sec", timeoutMs / 1000);
                info.put("auto_rotate", rot == 1);
                info.put("airplane_mode", air == 1);
            } catch (Exception ignored) {
            }

            int uiNight = ctx.getResources().getConfiguration().uiMode
                    & android.content.res.Configuration.UI_MODE_NIGHT_MASK;
            info.put("dark_mode", uiNight == android.content.res.Configuration.UI_MODE_NIGHT_YES);
            info.put("locale", Locale.getDefault().toLanguageTag());
            info.put("timezone", java.util.TimeZone.getDefault().getID());
            long uptimeMin = android.os.SystemClock.elapsedRealtime() / 60000L;
            info.put("uptime", (uptimeMin / 60) + "h " + (uptimeMin % 60) + "m");

            info.put("accessibility_active", VictorAccessibilityService.getInstance() != null);
            info.put("accessibility_setting_on", VictorAccessibilityService.isEnabledInSettings(ctx));
            info.put("notification_listener_active", VictorNotificationService.getInstance() != null);
            info.put("write_settings_granted", Settings.System.canWrite(ctx));
            info.put("pc_paired", VictorPcLinkClient.isPaired(ctx));
            info.put("pc_link_label", VictorPcLinkClient.getPairedLabel(ctx));
            info.put("cpu_cores", Runtime.getRuntime().availableProcessors());
            info.put("cpu_percent", readAndroidCpuPercent());
        } catch (Exception e) {
            try {
                info.put("error", e.getMessage());
            } catch (Exception ignored) {
            }
        }
        return info;
    }

    public static String getSystemPropertiesReport(Context ctx) {
        JSONObject t = getTelemetry(ctx);
        return "System Properties (" + t.optString("device") + "):\n"
                + "• Android: " + t.optString("android_version") + " (SDK " + t.optInt("sdk_int") + ", Patch " + t.optString("security_patch") + ")\n"
                + "• Battery: " + t.optInt("battery_percent") + "% (" + t.optString("charging_source") + ", " + t.optDouble("battery_temp_c") + "°C)\n"
                + "• Memory: " + t.optString("ram_used") + " / " + t.optString("ram_total") + " (" + t.optInt("ram_percent") + "%)\n"
                + "• Storage: " + t.optString("disk_free") + "\n"
                + "• Network: " + t.optString("network_type") + " · Wi-Fi " + (t.optBoolean("wifi_enabled") ? "ON" : "OFF")
                + " · BT " + (t.optBoolean("bluetooth_enabled") ? "ON" : "OFF")
                + " · Airplane " + (t.optBoolean("airplane_mode") ? "ON" : "OFF") + "\n"
                + "• Display: Brightness " + t.optInt("brightness_pct") + "%"
                + (t.optBoolean("auto_brightness") ? " (Auto)" : " (Manual)")
                + " · Timeout " + t.optInt("screen_timeout_sec") + "s · Auto-Rotate " + (t.optBoolean("auto_rotate") ? "ON" : "OFF")
                + " · Dark Mode " + (t.optBoolean("dark_mode") ? "ON" : "OFF") + "\n"
                + "• Audio: Media " + t.optInt("media_volume_pct") + "% · Ringer " + t.optString("ringer_mode")
                + " · DND " + (t.optBoolean("dnd_active") ? "ON" : "OFF") + "\n"
                + "• Power Saver: " + (t.optBoolean("power_save") ? "ON" : "OFF")
                + " · Uptime: " + t.optString("uptime") + " · TZ: " + t.optString("timezone") + "\n"
                + "• Access: A11y " + (t.optBoolean("accessibility_active") ? "LIVE" : (t.optBoolean("accessibility_setting_on") ? "BOUND-STALE" : "OFF"))
                + " · WriteSettings " + (t.optBoolean("write_settings_granted") ? "ON" : "OFF")
                + " · NotifHub " + (t.optBoolean("notification_listener_active") ? "ON" : "OFF");
    }

    private static int readAndroidCpuPercent() {
        // Non-blocking fallback: Android 8+ SELinux blocks /proc/stat for user apps.
        // Avoid Thread.sleep(120) so UI/telemetry reads never stall.
        try {
            long total = Runtime.getRuntime().totalMemory();
            long free = Runtime.getRuntime().freeMemory();
            if (total > 0) {
                return (int) Math.max(1, Math.min(99, Math.round(((total - free) * 100.0) / total)));
            }
        } catch (Exception ignored) {
        }
        return 0;
    }

    public static String normalizeVoiceInput(String rawInput) {
        String text = rawInput == null ? "" : rawInput.trim();
        // Strip leading wake/politeness prefixes and trailing sentence punctuation from voice transcripts.
        text = text.replaceFirst("(?i)^(?:hey|ok|okay|hi|yo)?[\\s,]*victor[\\s,:-]*", "");
        text = text.replaceFirst("(?i)^(?:please|kindly|can you|could you|would you)[\\s,]+", "");
        text = text.replaceAll("[.!?]+$", "").trim();
        return text;
    }

    public static String executeNaturalCommand(Context ctx, String rawInput) {
        String text = normalizeVoiceInput(rawInput);
        if (text.isEmpty()) {
            return "Please enter or speak a command.";
        }
        String lower = text.toLowerCase(Locale.ROOT);
        VictorVaultDb vault = new VictorVaultDb(ctx);

        // 0. Top-Middle Orb Lock / Center & Autonomous Mobile Task Manager
        if (lower.equals("lock orb") || lower.equals("pin orb") || lower.equals("orb lock")) {
            VictorOverlayService.setOrbLocked(ctx, true);
            return "Top-middle orb position locked.";
        }
        if (lower.equals("unlock orb") || lower.equals("unpin orb") || lower.equals("orb unlock")) {
            VictorOverlayService.setOrbLocked(ctx, false);
            return "Top-middle orb unlocked — drag freely to reposition.";
        }
        if (lower.equals("center orb") || lower.equals("reset orb") || lower.contains("orb top middle")) {
            VictorOverlayService.centerOrb();
            return "Centered orb at top-middle of the screen.";
        }
        if (lower.contains("auto manage on") || lower.contains("enable auto manage") || lower.equals("autopilot on")) {
            VictorMobileAutopilot.setEnabled(ctx, true);
            return "Autonomous mobile task management enabled.";
        }
        if (lower.contains("auto manage off") || lower.contains("disable auto manage") || lower.equals("autopilot off")) {
            VictorMobileAutopilot.setEnabled(ctx, false);
            return "Autonomous mobile task management paused.";
        }
        if (lower.equals("auto summary") || lower.equals("autopilot status") || lower.equals("auto report") || lower.equals("autopilot")) {
            VictorMobileAutopilot.runHealthCycle(ctx);
            return VictorMobileAutopilot.getSummaryReport(ctx);
        }
        if (lower.equals("system access") || lower.equals("check permissions") || lower.equals("permission status") || lower.equals("access audit")) {
            return VictorMobileAutopilot.getSystemAccessAudit(ctx);
        }
        if (lower.startsWith("add task ") || lower.startsWith("remind me to ") || lower.startsWith("create task ")) {
            String title = text.replaceFirst("(?i)^(add\\s+task|remind\\s+me\\s+to|create\\s+task)\\s+", "").trim();
            long id = vault.addTask(title, "task", "open", "Added via voice/command");
            return "Added mobile task #" + id + ": " + title;
        }
        if (lower.equals("list tasks") || lower.equals("mobile tasks") || lower.equals("my tasks") || lower.equals("tasks")) {
            List<String> tasks = vault.listTasks("open", "", 15);
            return tasks.isEmpty()
                    ? "No open mobile tasks. Say 'add task <title>' to create one."
                    : "Open Mobile Tasks (" + tasks.size() + "):\n" + String.join("\n", tasks);
        }
        if (lower.equals("drafts") || lower.equals("show drafts") || lower.equals("reply drafts")) {
            List<String> drafts = vault.listTasks("open", "draft", 10);
            return drafts.isEmpty()
                    ? "No pending auto-generated reply drafts."
                    : "Auto-Generated Reply Drafts (" + drafts.size() + "):\n" + String.join("\n", drafts);
        }
        if (lower.matches("(?i)^(complete|done|finish)\\s+task\\s+#?\\d+$")) {
            Matcher tm = Pattern.compile("\\d+").matcher(lower);
            if (tm.find()) {
                long tid = Long.parseLong(tm.group());
                return vault.completeTask(tid)
                        ? "Marked mobile task #" + tid + " as done."
                        : "Task #" + tid + " not found.";
            }
        }

        // 1. Hardware: Flashlight / Torch
        if (lower.contains("flashlight") || lower.contains("torch")) {
            return setFlashlight(ctx, !lower.contains("off"));
        }

        // 2. Navigation & System UI Automation (Accessibility)
        if (lower.equals("home") || lower.contains("go home") || lower.equals("home screen")) {
            return triggerAccessibilityAction("home", "Returned to Home screen.");
        }
        if (lower.equals("back") || lower.contains("go back")) {
            return triggerAccessibilityAction("back", "Navigated Back.");
        }
        if (lower.contains("recent") || lower.contains("app switcher")) {
            return triggerAccessibilityAction("recents", "Opened Recent Apps.");
        }
        if (lower.contains("screenshot") || lower.contains("capture screen") || lower.contains("take a screenshot")) {
            return triggerAccessibilityAction("screenshot", "Captured smartphone screenshot.");
        }
        if (lower.contains("lock screen") || lower.equals("lock phone") || lower.equals("lock device")) {
            return triggerAccessibilityAction("lock", "Locked phone screen.");
        }
        if (lower.contains("quick settings") || lower.contains("control center")) {
            return triggerAccessibilityAction("quick_settings", "Opened Quick Settings panel.");
        }
        if (lower.contains("power menu") || lower.contains("power dialog")) {
            return triggerAccessibilityAction("power_dialog", "Opened Power Menu.");
        }
        if (lower.contains("split screen")) {
            return triggerAccessibilityAction("split_screen", "Toggled split screen.");
        }
        if (lower.equals("read screen") || lower.contains("what is on my screen") || lower.contains("what's on my screen")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null ? acc.readScreenSummary() : "Enable VICTOR System Automation in Accessibility Settings.";
        }
        if (lower.equals("ui tree") || lower.contains("inspect screen")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null ? acc.dumpUiTreeJson() : "Enable VICTOR System Automation in Accessibility Settings.";
        }
        if (lower.contains("notification") && (lower.contains("read") || lower.contains("check") || lower.contains("list") || lower.contains("my"))) {
            JSONArray arr = VictorNotificationService.getRecentArray();
            if (arr.length() == 0) {
                return "No notifications captured yet. Enable VICTOR Notification Hub in Android settings.";
            }
            StringBuilder sb = new StringBuilder("Recent Notifications (" + arr.length() + "):\n");
            for (int i = 0; i < Math.min(8, arr.length()); i++) {
                JSONObject o = arr.optJSONObject(i);
                if (o != null) {
                    sb.append("• [").append(o.optString("package")).append("] ")
                      .append(o.optString("title")).append(": ").append(o.optString("text")).append("\n");
                }
            }
            return sb.toString().trim();
        }
        if (lower.contains("show notification") || lower.contains("open notification")) {
            return triggerAccessibilityAction("notifications", "Expanded Notification shade.");
        }

        // 3. Real System Property Queries & Hardware Controls
        boolean isStatusQuery = lower.startsWith("is ") || lower.startsWith("check ")
                || lower.startsWith("what is ") || lower.startsWith("what's ")
                || lower.startsWith("get ") || lower.endsWith(" status");
        if (lower.contains("system propert") || lower.contains("device info") || lower.contains("phone info")
                || lower.contains("phone specs") || lower.contains("hardware info") || lower.equals("props")) {
            return getSystemPropertiesReport(ctx);
        }
        if (isStatusQuery && (lower.contains("wifi") || lower.contains("wi-fi") || lower.contains("network") || lower.contains("internet"))) {
            JSONObject t = getTelemetry(ctx);
            return "Network: " + t.optString("network_type") + " · Wi-Fi is " + (t.optBoolean("wifi_enabled") ? "ON" : "OFF") + ".";
        }
        if (isStatusQuery && lower.contains("bluetooth")) {
            JSONObject t = getTelemetry(ctx);
            return "Bluetooth is " + (t.optBoolean("bluetooth_enabled") ? "ON" : "OFF") + ".";
        }
        if (isStatusQuery && (lower.contains("airplane") || lower.contains("flight mode"))) {
            JSONObject t = getTelemetry(ctx);
            return "Airplane Mode is " + (t.optBoolean("airplane_mode") ? "ON" : "OFF") + ".";
        }
        if (isStatusQuery && (lower.contains("dnd") || lower.contains("do not disturb"))) {
            JSONObject t = getTelemetry(ctx);
            return "Do Not Disturb is " + (t.optBoolean("dnd_active") ? "ON" : "OFF") + ".";
        }
        if (isStatusQuery && (lower.contains("battery saver") || lower.contains("power saver"))) {
            JSONObject t = getTelemetry(ctx);
            return "Battery Saver is " + (t.optBoolean("power_save") ? "ON" : "OFF") + ".";
        }
        if (lower.contains("uptime") || (lower.contains("temperature") && lower.contains("battery"))
                || lower.contains("charging status") || lower.contains("dark mode") || lower.contains("ringer mode")) {
            JSONObject t = getTelemetry(ctx);
            if (lower.contains("uptime")) return "Device uptime: " + t.optString("uptime") + ".";
            if (lower.contains("temperature")) return "Battery temperature: " + t.optDouble("battery_temp_c") + "°C.";
            if (lower.contains("charging")) return "Battery " + t.optInt("battery_percent") + "% (" + t.optString("charging_source") + ").";
            if (lower.contains("dark mode")) return "Dark Mode is " + (t.optBoolean("dark_mode") ? "ON" : "OFF") + ".";
            return "Ringer mode is " + t.optString("ringer_mode") + ".";
        }
        if (lower.contains("auto brightness") || lower.contains("adaptive brightness")) {
            if (!Settings.System.canWrite(ctx)) {
                openSettingsSafe(ctx, new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + ctx.getPackageName())),
                        new Intent(Settings.ACTION_DISPLAY_SETTINGS));
                return "Grant 'Modify system settings' so VICTOR can switch auto-brightness.";
            }
            boolean on = !lower.contains("off") && !lower.contains("disable");
            Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE,
                    on ? Settings.System.SCREEN_BRIGHTNESS_MODE_AUTOMATIC : Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
            return "Auto-brightness turned " + (on ? "ON." : "OFF.");
        }
        if (lower.contains("auto rotate") || lower.contains("rotation lock")) {
            if (!Settings.System.canWrite(ctx)) {
                openSettingsSafe(ctx, new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + ctx.getPackageName())),
                        new Intent(Settings.ACTION_DISPLAY_SETTINGS));
                return "Grant 'Modify system settings' so VICTOR can switch auto-rotate.";
            }
            boolean enableRot = lower.contains("rotation lock") ? (lower.contains("off") || lower.contains("unlock"))
                    : (!lower.contains("off") && !lower.contains("disable"));
            Settings.System.putInt(ctx.getContentResolver(), Settings.System.ACCELEROMETER_ROTATION, enableRot ? 1 : 0);
            return "Auto-rotate turned " + (enableRot ? "ON." : "OFF.");
        }
        if (lower.contains("screen timeout")) {
            if (!Settings.System.canWrite(ctx)) {
                openSettingsSafe(ctx, new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + ctx.getPackageName())),
                        new Intent(Settings.ACTION_DISPLAY_SETTINGS));
                return "Grant 'Modify system settings' so VICTOR can change screen timeout.";
            }
            Matcher tm = Pattern.compile("(\\d+)\\s*(s|sec|second|m|min|minute)?").matcher(lower);
            if (tm.find()) {
                int v = Integer.parseInt(tm.group(1));
                String unit = tm.group(2) == null ? "s" : tm.group(2);
                int ms = Math.max(15000, Math.min(30 * 60000, unit.startsWith("m") ? v * 60000 : v * 1000));
                Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_OFF_TIMEOUT, ms);
                return "Screen timeout set to " + (ms / 1000) + " seconds.";
            }
            return "Current screen timeout is " + getTelemetry(ctx).optInt("screen_timeout_sec") + " seconds.";
        }
        if (lower.contains("do not disturb") || lower.equals("dnd on") || lower.equals("dnd off")) {
            return setDoNotDisturb(ctx, !lower.contains("off") && !lower.contains("disable"));
        }
        if (lower.contains("silent mode") || lower.equals("mute phone") || lower.equals("put phone on silent")) {
            return setRingerMode(ctx, AudioManager.RINGER_MODE_SILENT, "Phone set to Silent mode.");
        }
        if (lower.contains("vibrate mode") || lower.equals("put phone on vibrate")) {
            return setRingerMode(ctx, AudioManager.RINGER_MODE_VIBRATE, "Phone set to Vibrate mode.");
        }
        if (lower.contains("normal mode") || lower.contains("ring mode") || lower.equals("unmute phone")) {
            return setRingerMode(ctx, AudioManager.RINGER_MODE_NORMAL, "Phone ringer set to Normal mode.");
        }
        if (lower.contains("wifi") || lower.contains("wi-fi")) {
            Intent primary = new Intent(Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                    ? Settings.Panel.ACTION_WIFI
                    : Settings.ACTION_WIFI_SETTINGS);
            openSettingsSafe(ctx, primary, new Intent(Settings.ACTION_WIFI_SETTINGS));
            return "Android 10+ requires the system panel for Wi-Fi toggles — opened Wi-Fi panel.";
        }
        if (lower.contains("mobile data") || lower.contains("cellular")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_DATA_ROAMING_SETTINGS), new Intent(Settings.ACTION_WIRELESS_SETTINGS));
            return "Opened Mobile Data settings (OS-restricted toggle).";
        }
        if (lower.contains("airplane mode") || lower.contains("flight mode")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_AIRPLANE_MODE_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Airplane Mode settings (OS-restricted toggle).";
        }
        if (lower.contains("hotspot") || lower.contains("tethering")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_WIRELESS_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Hotspot & Wireless settings.";
        }
        if (lower.contains("location settings") || lower.contains("turn on gps") || lower.contains("gps settings")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Location / GPS settings.";
        }
        if (lower.contains("battery saver") || lower.contains("power saver")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_BATTERY_SAVER_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Battery Saver settings.";
        }
        if (lower.contains("sound settings")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_SOUND_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Sound settings.";
        }
        if (lower.contains("storage settings")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_INTERNAL_STORAGE_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Storage settings.";
        }
        if (lower.contains("accessibility settings")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Accessibility settings.";
        }
        if (lower.contains("bluetooth")) {
            openSettingsSafe(ctx, new Intent(Settings.ACTION_BLUETOOTH_SETTINGS), new Intent(Settings.ACTION_SETTINGS));
            return "Opened Bluetooth settings (OS-restricted toggle on Android 12+).";
        }
        if (lower.contains("brightness") || lower.contains("display settings")) {
            if (isStatusQuery) {
                JSONObject t = getTelemetry(ctx);
                return "Screen brightness is " + t.optInt("brightness_pct") + "%"
                        + (t.optBoolean("auto_brightness") ? " (Auto)." : " (Manual).");
            }
            return handleBrightnessCommand(ctx, lower);
        }
        if (lower.contains("volume")) {
            return handleVolumeCommand(ctx, lower);
        }
        if (lower.equals("play") || lower.equals("pause") || lower.equals("resume") || lower.equals("stop music")
                || lower.contains("play pause") || lower.contains("next track") || lower.contains("next song")
                || lower.contains("skip song") || lower.contains("skip track") || lower.contains("previous track")
                || lower.contains("previous song")) {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                int code = (lower.contains("next") || lower.contains("skip")) ? KeyEvent.KEYCODE_MEDIA_NEXT
                        : (lower.contains("previous") ? KeyEvent.KEYCODE_MEDIA_PREVIOUS
                        : (lower.contains("stop music") ? KeyEvent.KEYCODE_MEDIA_STOP
                        : KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE));
                am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, code));
                am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, code));
                return "Media command executed.";
            }
        }
        if (lower.contains("take a selfie") || lower.equals("selfie")) {
            Intent cam = new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)
                    .putExtra("android.intent.extras.CAMERA_FACING", 1)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(cam);
            return "Opened front camera for selfie.";
        }
        if (lower.contains("take a photo") || lower.contains("take photo") || lower.contains("take picture") || lower.equals("camera")) {
            ctx.startActivity(new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened camera.";
        }
        if (lower.contains("record video") || lower.contains("take a video")) {
            ctx.startActivity(new Intent(MediaStore.INTENT_ACTION_VIDEO_CAMERA).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened video camera.";
        }

        // 4. Security Posture, Cyber Recon, Business & Telemetry
        if (lower.startsWith("scan ") || lower.startsWith("port scan ") || lower.startsWith("audit http")) {
            String target = text.replaceFirst("(?i)^(port\\s+scan|audit\\s+http|scan)\\s+", "").trim();
            return VictorSecurityEngine.scanTarget(target);
        }
        if (lower.contains("audit apps") || lower.equals("list apps") || lower.equals("apps")) {
            return VictorSecurityEngine.auditInstalledApps(ctx);
        }
        if (lower.contains("security") && (lower.contains("report") || lower.contains("audit") || lower.contains("posture") || lower.contains("tools") || lower.contains("arsenal"))) {
            return VictorSecurityEngine.generatePostureReport(ctx)
                    + "\n\nNative Recon Commands:\n• scan <host/IP> (20-port TCP socket probe)\n• scan https://example.com (HTTP/TLS header audit)\n• audit apps (User vs System package inventory)";
        }
        if (lower.startsWith("add lead ") && text.contains(":")) {
            String[] segs = text.substring(9).split(":", 3);
            String client = segs.length > 0 ? segs[0].trim() : "";
            String scope = segs.length > 1 ? segs[1].trim() : "Advisory";
            double usd = 0.0;
            if (segs.length > 2) {
                try {
                    usd = Double.parseDouble(segs[2].replaceAll("[^0-9.]", ""));
                } catch (Exception ignored) {
                }
            }
            if (client.isEmpty()) {
                return "Usage: add lead <client>: <scope>: <amount_usd>";
            }
            long id = vault.addLead(client, scope, usd, "active");
            return "Recorded real engagement #" + id + ": " + client + " ($" + Math.round(usd) + ").";
        }
        if (lower.contains("scout") || lower.contains("lead") || lower.contains("business") || lower.contains("revenue")) {
            return VictorBusinessEngine.scoutOpportunities(ctx);
        }
        if (lower.contains("briefing") || lower.contains("daily digest")) {
            return VictorBusinessEngine.generateDailyBriefing(ctx);
        }
        if (lower.contains("memory") || lower.equals("vault")) {
            List<String> all = vault.queryItems("", "", 12);
            return all.isEmpty()
                    ? "Cognitive Vault is empty. Store knowledge with: learn <fact>, teach rule <rule>, or save note <title>: <body>."
                    : "Cognitive Vault (" + all.size() + " recent nodes):\n" + String.join("\n", all);
        }
        if (lower.contains("battery") || lower.contains("status") || lower.contains("telemetry") || lower.contains("ram") || lower.contains("system") && lower.contains("check")) {
            JSONObject tel = getTelemetry(ctx);
            return "### Android Host Telemetry\n"
                    + "Device: " + tel.optString("device") + " (Android " + tel.optString("android_version") + ")\n"
                    + "Battery: " + tel.optInt("battery_percent") + "%\n"
                    + "CPU Load: " + tel.optInt("cpu_percent") + "% (" + tel.optInt("cpu_cores") + " cores)\n"
                    + "RAM: " + tel.optString("ram_used") + " / " + tel.optString("ram_total") + " (" + tel.optInt("ram_percent") + "%)\n"
                    + "Storage: " + tel.optString("disk_free") + "\n"
                    + "PC Link: " + tel.optString("pc_link_label");
        }

        // 5. Cognitive Vault, Notes & PDF Publisher
        if (lower.startsWith("learn ") || lower.startsWith("remember ")) {
            String fact = text.substring(text.indexOf(' ') + 1).trim();
            long id = vault.saveItem("fact", "Fact", fact, "vault,fact");
            return "Indexed into Cognitive Vault (#" + id + "): " + fact;
        }
        if (lower.startsWith("teach rule ") || lower.startsWith("rule ")) {
            String rule = text.replaceFirst("(?i)^(teach\\s+rule|rule)\\s*[:\\-]?\\s*", "").trim();
            long id = vault.saveItem("rule", "Directive", rule, "vault,rule");
            return "Stored Behavioral Rule (#" + id + "): " + rule;
        }
        if (lower.startsWith("save note ") || lower.startsWith("note ")) {
            String rawNote = text.replaceFirst("(?i)^(save\\s+note|note)\\s*[:\\-]?\\s*", "").trim();
            String title = rawNote.contains(":") ? rawNote.substring(0, rawNote.indexOf(':')).trim() : "Note";
            String body = rawNote.contains(":") ? rawNote.substring(rawNote.indexOf(':') + 1).trim() : rawNote;
            long id = vault.saveItem("note", title, body, "note");
            return "Saved permanent note #" + id + " [" + title + "].";
        }
        if (lower.startsWith("list notes") || lower.equals("notes")) {
            List<String> notes = vault.queryItems("note", "", 10);
            return notes.isEmpty() ? "Notes vault is empty." : String.join("\n", notes);
        }
        if (lower.startsWith("recall ")) {
            String q = text.substring(7).trim();
            List<String> matches = vault.queryItems("", q, 8);
            return matches.isEmpty() ? "No matching vault records for '" + q + "'." : String.join("\n", matches);
        }
        if (lower.startsWith("create pdf ") || lower.startsWith("pdf ")) {
            String spec = text.replaceFirst("(?i)^(create\\s+pdf|pdf)\\s*[:\\-]?\\s*", "").trim();
            String title = spec.contains(":") ? spec.substring(0, spec.indexOf(':')).trim() : "VICTOR Report";
            String body = spec.contains(":") ? spec.substring(spec.indexOf(':') + 1).trim() : spec;
            return VictorPdfPublisher.publishPdf(ctx, title, body);
        }

        // 6. Calling, SMS/WhatsApp/Email Composers, Alarms, Timers & Calendar
        if (lower.startsWith("call ") || lower.startsWith("dial ")) {
            String target = text.replaceFirst("(?i)^(call|dial)\\s+", "").trim();
            return placeCall(ctx, target);
        }
        if (lower.startsWith("whatsapp ")) {
            String rest = text.substring(9).trim();
            Matcher wm = Pattern.compile("^(?:to\\s+)?(.+?)\\s+(?:saying|message|:)\\s+(.+)$", Pattern.CASE_INSENSITIVE).matcher(rest);
            if (wm.find()) {
                return composeWhatsApp(ctx, wm.group(1).trim(), wm.group(2).trim());
            }
            if (rest.contains(":")) {
                int c = rest.indexOf(':');
                return composeWhatsApp(ctx, rest.substring(0, c).trim(), rest.substring(c + 1).trim());
            }
            String chatTarget = rest.replaceFirst("(?i)^(?:open\\s+)?(?:chat\\s+(?:with\\s+)?|search\\s+(?:for\\s+)?)", "").trim();
            if (!chatTarget.isEmpty() && !chatTarget.equalsIgnoreCase("whatsapp")) {
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                launchAppByName(ctx, "whatsapp");
                if (acc != null) {
                    try { Thread.sleep(450L); } catch (InterruptedException ignored) {}
                    return acc.openChatByName(chatTarget)
                            ? "Opened WhatsApp chat with " + chatTarget + "."
                            : "Opened WhatsApp, searched '" + chatTarget + "' — check screen.";
                }
                return "Opened WhatsApp. Enable Accessibility in SETUP -> Permissions to open '" + chatTarget + "' automatically.";
            }
            return launchAppByName(ctx, "whatsapp");
        }
        if (lower.startsWith("open chat ") || lower.startsWith("open conversation ")) {
            String chatName = text.replaceFirst("(?i)^open\\s+(?:chat|conversation)\\s+(?:with\\s+)?", "").trim();
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            if (acc == null) {
                return "Enable VICTOR System Automation in Accessibility Settings to open chats.";
            }
            return acc.openChatByName(chatName)
                    ? "Opened chat with " + chatName + "."
                    : "Could not find chat matching '" + chatName + "' on the current screen.";
        }
        if (lower.startsWith("email ") || lower.startsWith("send email to ")) {
            Matcher em = Pattern.compile("(?i)(?:send\\s+)?email\\s+(?:to\\s+)?([^\\s]+@[^\\s]+)(?:\\s+subject\\s+(.+?))?(?:\\s+body\\s+(.+))?$").matcher(text);
            if (em.find()) {
                return composeEmail(ctx, em.group(1), em.group(2) != null ? em.group(2).trim() : "", em.group(3) != null ? em.group(3).trim() : "");
            }
        }
        if ((lower.startsWith("sms ") || lower.startsWith("text ") || lower.startsWith("send message to ") || lower.startsWith("message ")) && text.contains(":")) {
            int colon = text.indexOf(':');
            String prefix = text.substring(0, colon).replaceFirst("(?i)^(send\\s+message\\s+to|message|sms|text)\\s+", "").trim();
            String msg = text.substring(colon + 1).trim();
            return composeSms(ctx, prefix, msg);
        }
        if (lower.startsWith("text ") || lower.startsWith("sms ") || lower.startsWith("send message to ")) {
            Matcher sm = Pattern.compile("(?i)^(?:send\\s+message\\s+to|sms|text)\\s+(.+?)\\s+(?:saying|that|message)\\s+(.+)$").matcher(text);
            if (sm.find()) {
                return composeSms(ctx, sm.group(1).trim(), sm.group(2).trim());
            }
        }
        if (lower.contains("show alarms") || lower.equals("alarms")) {
            ctx.startActivity(new Intent(AlarmClock.ACTION_SHOW_ALARMS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened alarms.";
        }
        if (lower.contains("alarm")) {
            Matcher m = Pattern.compile("(?i)\\b(\\d{1,2})(?::(\\d{2}))?\\s*(am|pm|a\\.m\\.|p\\.m\\.)?\\b").matcher(text);
            if (m.find()) {
                int hour = Integer.parseInt(m.group(1));
                int min = m.group(2) != null ? Integer.parseInt(m.group(2)) : 0;
                String ampm = m.group(3) != null ? m.group(3).toLowerCase(Locale.ROOT) : "";
                if (ampm.startsWith("p") && hour < 12) hour += 12;
                if (ampm.startsWith("a") && hour == 12) hour = 0;
                if (hour >= 0 && hour <= 23 && min >= 0 && min <= 59) {
                    Intent alarm = new Intent(AlarmClock.ACTION_SET_ALARM)
                            .putExtra(AlarmClock.EXTRA_HOUR, hour)
                            .putExtra(AlarmClock.EXTRA_MINUTES, min)
                            .putExtra(AlarmClock.EXTRA_MESSAGE, "VICTOR Alarm")
                            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    ctx.startActivity(alarm);
                    return String.format(Locale.US, "Scheduled alarm for %02d:%02d.", hour, min);
                }
            }
        }
        if (lower.contains("timer") && text.matches(".*\\b\\d+\\b.*")) {
            Matcher m = Pattern.compile("\\b(\\d+)\\b").matcher(text);
            if (m.find()) {
                int val = Integer.parseInt(m.group(1));
                int secs = lower.contains("hour") ? val * 3600 : (lower.contains("minute") ? val * 60 : val);
                Intent timer = new Intent(AlarmClock.ACTION_SET_TIMER)
                        .putExtra(AlarmClock.EXTRA_LENGTH, secs)
                        .putExtra(AlarmClock.EXTRA_MESSAGE, "VICTOR Timer")
                        .putExtra(AlarmClock.EXTRA_SKIP_UI, false)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(timer);
                return "Started countdown timer for " + secs + "s.";
            }
        }
        if (lower.startsWith("calendar event ") || lower.startsWith("schedule event ") || lower.startsWith("create event ")) {
            String title = text.replaceFirst("(?i)^(calendar\\s+event|schedule\\s+event|create\\s+event)\\s+", "").trim();
            Intent cal = new Intent(Intent.ACTION_INSERT)
                    .setData(CalendarContract.Events.CONTENT_URI)
                    .putExtra(CalendarContract.Events.TITLE, title)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(cal);
            return "Opened calendar event draft: " + title;
        }

        // 7. Touch Gestures, Typing, Scroll/Swipe, Clipboard, Maps/Media/URL & App Launch
        if (lower.startsWith("type ") || lower.startsWith("enter text ")) {
            String toType = text.replaceFirst("(?i)^(type|enter\\s+text)\\s+", "");
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            if (acc == null) {
                return "Enable VICTOR System Automation in Accessibility Settings to type text.";
            }
            return acc.typeText(toType) ? "Typed text into active field." : "No editable text field focused.";
        }
        if (lower.equals("press enter") || lower.equals("hit enter") || lower.equals("submit")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.pressEnter() ? "Pressed enter." : "Enable VICTOR System Automation or focus an input field.";
        }
        if (lower.contains("scroll down") || lower.equals("swipe up")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.swipeDirection("down") ? "Scrolled down." : "Enable VICTOR System Automation to scroll.";
        }
        if (lower.contains("scroll up") || lower.equals("swipe down")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.swipeDirection("up") ? "Scrolled up." : "Enable VICTOR System Automation to scroll.";
        }
        if (lower.contains("swipe left")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.swipeDirection("left") ? "Swiped left." : "Enable VICTOR System Automation to swipe.";
        }
        if (lower.contains("swipe right")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.swipeDirection("right") ? "Swiped right." : "Enable VICTOR System Automation to swipe.";
        }
        if (lower.startsWith("long press ")) {
            String label = text.substring(11).trim();
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            if (acc == null) {
                return "Enable VICTOR System Automation in Accessibility Settings to long press controls.";
            }
            return acc.longPressNodeByText(label)
                    ? "Long-pressed '" + label + "'."
                    : "No control found matching '" + label + "'.";
        }
        if (lower.startsWith("copy ")) {
            String clipText = text.substring(5).trim();
            android.content.ClipboardManager cb = (android.content.ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cb != null) {
                cb.setPrimaryClip(android.content.ClipData.newPlainText("VICTOR", clipText));
                return "Copied to Android clipboard.";
            }
        }
        if (lower.equals("clipboard") || lower.equals("read clipboard")) {
            android.content.ClipboardManager cb = (android.content.ClipboardManager) ctx.getSystemService(Context.CLIPBOARD_SERVICE);
            if (cb != null && cb.hasPrimaryClip() && cb.getPrimaryClip() != null && cb.getPrimaryClip().getItemCount() > 0) {
                CharSequence clip = cb.getPrimaryClip().getItemAt(0).coerceToText(ctx);
                return "Clipboard:\n" + clip;
            }
            return "Android clipboard is empty.";
        }
        if (lower.startsWith("tap ") || lower.startsWith("click ")) {
            String arg = text.substring(text.indexOf(' ') + 1).trim();
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            if (acc == null) {
                return "Enable VICTOR System Automation in Accessibility Settings to tap controls.";
            }
            Matcher xy = Pattern.compile("^(\\d+(?:\\.\\d+)?)[\\s,]+(\\d+(?:\\.\\d+)?)$").matcher(arg);
            if (xy.find()) {
                float x = Float.parseFloat(xy.group(1));
                float y = Float.parseFloat(xy.group(2));
                return acc.tapAt(x, y) ? "Tapped coordinates (" + Math.round(x) + ", " + Math.round(y) + ")." : "Tap failed.";
            }
            if (arg.equalsIgnoreCase("search box") || arg.equalsIgnoreCase("search bar") || arg.equalsIgnoreCase("search icon")) {
                return acc.tapSearchBox()
                        ? "Tapped search box."
                        : "Could not find search box on the current screen.";
            }
            return acc.clickNodeByText(arg)
                    ? "Tapped UI control matching '" + arg + "'."
                    : "No clickable control found matching '" + arg + "'.";
        }
        if (lower.startsWith("navigate to ") || lower.startsWith("directions to ")) {
            String place = text.replaceFirst("(?i)^(navigate|directions)\\s+to\\s+", "").trim();
            String encoded = Uri.encode(place);
            try {
                Intent nav = new Intent(Intent.ACTION_VIEW, Uri.parse("google.navigation:q=" + encoded))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(nav);
                return "Started navigation to " + place + ".";
            } catch (Exception e) {
                Intent geo = new Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=" + encoded))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(geo);
                return "Opened maps for " + place + ".";
            }
        }
        if (lower.startsWith("search youtube for ") || lower.startsWith("play on youtube ")) {
            String q = text.replaceFirst("(?i)^(search\\s+youtube\\s+for|play\\s+on\\s+youtube)\\s+", "").trim();
            try {
                Intent yt = new Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + Uri.encode(q)))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(yt);
                return "Searching YouTube for " + q + ".";
            } catch (Exception e) {
                return "YouTube launch error: " + e.getMessage();
            }
        }
        if (lower.startsWith("open http://") || lower.startsWith("open https://")) {
            String u = text.substring(5).trim();
            ctx.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(u)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened URL " + u + ".";
        }
        if (lower.startsWith("open ") || lower.startsWith("launch ")) {
            Matcher macro = Pattern.compile("(?i)^(?:open|launch)\\s+(.+?)\\s+and\\s+(search|type|open\\s+chat)\\s+(?:for\\s+)?(.+)$").matcher(text);
            if (macro.find()) {
                String appName = macro.group(1).trim();
                String act = macro.group(2).toLowerCase(Locale.ROOT).replaceAll("\\s+", " ");
                String payload = macro.group(3).trim();
                String launchMsg = launchAppByName(ctx, appName);
                VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
                if (acc == null) {
                    return launchMsg + " (Enable Accessibility in SETUP -> Permissions to " + act + " automatically.)";
                }
                if ("open chat".equals(act)) {
                    try { Thread.sleep(450L); } catch (InterruptedException ignored) {}
                    return acc.openChatByName(payload)
                            ? launchMsg + " Opened chat '" + payload + "'."
                            : launchMsg + " Searched for chat '" + payload + "'.";
                }
                boolean typed = false;
                boolean tappedSearch = false;
                for (int attempt = 0; attempt < 8; attempt++) {
                    try {
                        Thread.sleep(220L);
                    } catch (InterruptedException ignored) {
                        break;
                    }
                    if ("search".equals(act) && !tappedSearch && acc.tapSearchBox()) {
                        tappedSearch = true;
                        try { Thread.sleep(240L); } catch (InterruptedException ignored) {}
                    }
                    if (acc.typeText(payload)) {
                        typed = true;
                        break;
                    }
                }
                if (typed && "search".equals(act)) {
                    acc.pressEnter();
                    return launchMsg + " Searched for '" + payload + "'.";
                }
                return typed
                        ? launchMsg + " Typed '" + payload + "'."
                        : launchMsg + " App opened, but no editable input field was found yet.";
            }
            String appQuery = text.substring(text.indexOf(' ') + 1).trim();
            if (appQuery.equalsIgnoreCase("settings")) {
                ctx.startActivity(new Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return "Opened Android Settings.";
            }
            return launchAppByName(ctx, appQuery);
        }

        // 8. Web Search & Public Web Fetch
        if (lower.startsWith("search here ") || lower.startsWith("search in app ")) {
            String q = text.replaceFirst("(?i)^search\\s+(?:here|in\\s+app)\\s+(?:for\\s+)?", "").trim();
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            if (acc == null) {
                return "Enable VICTOR System Automation in Accessibility Settings to search inside the active app.";
            }
            if (acc.tapSearchBox()) {
                try { Thread.sleep(260L); } catch (InterruptedException ignored) {}
            }
            if (acc.typeText(q)) {
                acc.pressEnter();
                return "Searched active app for '" + q + "'.";
            }
            return "Could not find an editable search field on this screen.";
        }
        if (lower.startsWith("search ")) {
            String q = text.substring(7).trim();
            return searchDuckDuckGo(q);
        }
        if (lower.startsWith("fetch ") && (lower.contains("http://") || lower.contains("https://"))) {
            return fetchWebText(text.substring(6).trim());
        }

        // 9. PC <-> Mobile Secure Link & Data Exchange
        if (lower.startsWith("pair pc ")) {
            String[] pArgs = text.substring(8).trim().split("\\s+", 2);
            if (pArgs.length < 2) {
                return "Usage: pair pc <http://PC_IP:8775> <6-digit-code>";
            }
            return VictorPcLinkClient.pairWithPc(ctx, pArgs[0], pArgs[1], "");
        }
        if (lower.equals("pc inbox") || lower.equals("read pc inbox") || lower.equals("sync")) {
            return VictorPcLinkClient.fetchInboxFromPc(ctx);
        }
        if (lower.startsWith("send to pc ") || lower.startsWith("share with pc ")) {
            String data = text.substring(text.indexOf("pc ") + 3).trim();
            return VictorPcLinkClient.sendDataToPc(ctx, "Mobile Drop", data);
        }
        if (lower.startsWith("ask pc ") || lower.startsWith("on pc ")) {
            String pcPrompt = text.substring(text.indexOf("pc ") + 3).trim();
            return VictorPcLinkClient.askPcVictor(ctx, pcPrompt);
        }
        if (lower.startsWith("pc ")) {
            return VictorPcLinkClient.execOnPc(ctx, text.substring(3).trim());
        }

        // 10. Gemini AI Query (injecting Vault Context + Device Telemetry + Anti-Hallucination Guard)
        return queryGemini(ctx, vault, text);
    }

    private static String setDoNotDisturb(Context ctx, boolean enable) {
        NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
        if (nm == null) {
            return "Notification manager unavailable.";
        }
        if (!nm.isNotificationPolicyAccessGranted()) {
            ctx.startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Grant Do Not Disturb access for VICTOR, then try again.";
        }
        nm.setInterruptionFilter(enable ? NotificationManager.INTERRUPTION_FILTER_NONE : NotificationManager.INTERRUPTION_FILTER_ALL);
        return enable ? "Do Not Disturb turned ON." : "Do Not Disturb turned OFF.";
    }

    private static String setRingerMode(Context ctx, int mode, String okMsg) {
        AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) {
            return "Audio manager unavailable.";
        }
        try {
            am.setRingerMode(mode);
            return okMsg;
        } catch (SecurityException e) {
            ctx.startActivity(new Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Grant Do Not Disturb policy access to switch ringer mode.";
        }
    }

    private static String handleBrightnessCommand(Context ctx, String lower) {
        Matcher pctMatcher = Pattern.compile("(\\d{1,3})\\s*%?").matcher(lower);
        boolean wantsChange = lower.contains("up") || lower.contains("down") || lower.contains("max") || lower.contains("min") || pctMatcher.find();
        if (!wantsChange || !Settings.System.canWrite(ctx)) {
            if (wantsChange && !Settings.System.canWrite(ctx)) {
                Intent i = new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS, Uri.parse("package:" + ctx.getPackageName()))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(i);
                return "Grant 'Modify system settings' so VICTOR can adjust screen brightness directly.";
            }
            ctx.startActivity(new Intent(Settings.ACTION_DISPLAY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened Display & Brightness settings.";
        }
        int cur = Settings.System.getInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, 128);
        int target = cur;
        Matcher m = Pattern.compile("\\b(\\d{1,3})\\b").matcher(lower);
        if (lower.contains("max")) {
            target = 255;
        } else if (lower.contains("min") || lower.contains("lowest")) {
            target = 15;
        } else if (m.find()) {
            int pct = Math.max(0, Math.min(100, Integer.parseInt(m.group(1))));
            target = Math.max(10, Math.round((pct / 100f) * 255f));
        } else if (lower.contains("up") || lower.contains("higher") || lower.contains("brighter")) {
            target = Math.min(255, cur + 50);
        } else if (lower.contains("down") || lower.contains("lower") || lower.contains("dimmer")) {
            target = Math.max(10, cur - 50);
        }
        Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS_MODE, Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL);
        Settings.System.putInt(ctx.getContentResolver(), Settings.System.SCREEN_BRIGHTNESS, target);
        return "Screen brightness set to " + Math.round((target * 100f) / 255f) + "%.";
    }

    private static String handleVolumeCommand(Context ctx, String lower) {
        AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
        if (am == null) {
            return "Audio manager unavailable.";
        }
        int stream = AudioManager.STREAM_MUSIC;
        String label = "media";
        if (lower.contains("alarm")) {
            stream = AudioManager.STREAM_ALARM;
            label = "alarm";
        } else if (lower.contains("ring")) {
            stream = AudioManager.STREAM_RING;
            label = "ring";
        } else if (lower.contains("call")) {
            stream = AudioManager.STREAM_VOICE_CALL;
            label = "call";
        }
        int max = Math.max(1, am.getStreamMaxVolume(stream));
        if (lower.contains("unmute")) {
            am.adjustStreamVolume(stream, AudioManager.ADJUST_UNMUTE, AudioManager.FLAG_SHOW_UI);
            return "Unmuted " + label + " volume.";
        }
        if (lower.contains("mute") || lower.contains("silent")) {
            am.adjustStreamVolume(stream, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
            return "Muted " + label + " volume.";
        }
        if (lower.contains("max") || lower.contains("full")) {
            am.setStreamVolume(stream, max, AudioManager.FLAG_SHOW_UI);
            return "Set " + label + " volume to 100%.";
        }
        Matcher m = Pattern.compile("\\b(\\d{1,3})\\b").matcher(lower);
        if (m.find()) {
            int pct = Math.max(0, Math.min(100, Integer.parseInt(m.group(1))));
            int idx = Math.round((pct / 100f) * max);
            am.setStreamVolume(stream, idx, AudioManager.FLAG_SHOW_UI);
            return "Set " + label + " volume to " + pct + "%.";
        }
        if (lower.contains("up") || lower.contains("raise") || lower.contains("louder") || lower.contains("increase")) {
            am.adjustStreamVolume(stream, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
            return "Raised " + label + " volume.";
        }
        if (lower.contains("down") || lower.contains("lower") || lower.contains("decrease") || lower.contains("quieter")) {
            am.adjustStreamVolume(stream, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
            return "Lowered " + label + " volume.";
        }
        int pct = Math.round((am.getStreamVolume(stream) * 100f) / max);
        return "Current " + label + " volume is " + pct + "%.";
    }

    public static String setFlashlight(Context ctx, boolean enable) {
        try {
            CameraManager cm = (CameraManager) ctx.getSystemService(Context.CAMERA_SERVICE);
            if (cm != null) {
                for (String id : cm.getCameraIdList()) {
                    CameraCharacteristics cc = cm.getCameraCharacteristics(id);
                    if (Boolean.TRUE.equals(cc.get(CameraCharacteristics.FLASH_INFO_AVAILABLE))) {
                        cm.setTorchMode(id, enable);
                        return enable ? "Flashlight turned ON." : "Flashlight turned OFF.";
                    }
                }
            }
            return "No camera flash hardware detected.";
        } catch (Exception e) {
            return "Flashlight control error: " + e.getMessage();
        }
    }

    private static String triggerAccessibilityAction(String action, String okMsg) {
        VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
        if (acc == null) {
            return "Accessibility Service inactive. Open Android Setup drawer and enable VICTOR System Automation.";
        }
        return acc.triggerGlobal(action) ? okMsg : "Failed executing system action: " + action;
    }

    private static String resolveContactPhone(Context ctx, String nameOrNum) {
        String digits = nameOrNum.replaceAll("[^0-9+*#]", "");
        if (digits.length() >= 3) {
            return digits;
        }
        if (ctx.checkSelfPermission(android.Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
            return "";
        }
        try (Cursor c = ctx.getContentResolver().query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                new String[]{ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME, ContactsContract.CommonDataKinds.Phone.NUMBER},
                ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " LIKE ?",
                new String[]{"%" + nameOrNum + "%"},
                null)) {
            if (c != null && c.moveToFirst()) {
                return c.getString(1).replaceAll("[^0-9+*#]", "");
            }
        } catch (Exception ignored) {
        }
        return "";
    }

    public static String placeCall(Context ctx, String target) {
        String resolved = resolveContactPhone(ctx, target);
        if (resolved.isEmpty()) {
            return "Could not resolve phone number for '" + target + "' (or Contacts permission not granted).";
        }
        try {
            boolean granted = ctx.checkSelfPermission(android.Manifest.permission.CALL_PHONE) == PackageManager.PERMISSION_GRANTED;
            Intent intent = new Intent(granted ? Intent.ACTION_CALL : Intent.ACTION_DIAL, Uri.parse("tel:" + resolved))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(intent);
            return granted ? "Calling " + target + " (" + resolved + ")." : "Opened dialer for " + resolved + ".";
        } catch (Exception e) {
            return "Call failed: " + e.getMessage();
        }
    }

    public static String composeSms(Context ctx, String destination, String message) {
        String resolved = resolveContactPhone(ctx, destination);
        if (resolved.isEmpty()) {
            return "Could not resolve recipient number for '" + destination + "'.";
        }
        try {
            Intent smsIntent = new Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + resolved))
                    .putExtra("sms_body", message)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(smsIntent);
            return "Opened SMS composer to " + resolved + ".";
        } catch (Exception e) {
            return "SMS composer error: " + e.getMessage();
        }
    }

    public static String composeWhatsApp(Context ctx, String destination, String message) {
        String resolved = resolveContactPhone(ctx, destination).replaceAll("[^0-9]", "");
        if (resolved.isEmpty()) {
            return "Could not resolve phone number for WhatsApp recipient '" + destination + "'.";
        }
        try {
            String url = "https://api.whatsapp.com/send?phone=" + resolved + "&text=" + URLEncoder.encode(message, "UTF-8");
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(i);
            return "Opened WhatsApp draft for " + destination + ".";
        } catch (Exception e) {
            return "WhatsApp launch error: " + e.getMessage();
        }
    }

    public static String composeEmail(Context ctx, String recipient, String subject, String body) {
        try {
            Intent email = new Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:" + recipient))
                    .putExtra(Intent.EXTRA_SUBJECT, subject)
                    .putExtra(Intent.EXTRA_TEXT, body)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(email);
            return "Opened email draft to " + recipient + ".";
        } catch (Exception e) {
            return "Email composer error: " + e.getMessage();
        }
    }

    private static final Map<String, String> APP_ALIASES = new HashMap<>();
    static {
        APP_ALIASES.put("play store", "com.android.vending");
        APP_ALIASES.put("youtube", "com.google.android.youtube");
        APP_ALIASES.put("gmail", "com.google.android.gm");
        APP_ALIASES.put("maps", "com.google.android.apps.maps");
        APP_ALIASES.put("chrome", "com.android.chrome");
        APP_ALIASES.put("whatsapp", "com.whatsapp");
        APP_ALIASES.put("instagram", "com.instagram.android");
        APP_ALIASES.put("spotify", "com.spotify.music");
        APP_ALIASES.put("telegram", "org.telegram.messenger");
        APP_ALIASES.put("phone", "dialer");
        APP_ALIASES.put("messages", "messaging");
        APP_ALIASES.put("browser", "chrome");
    }

    public static boolean openSettingsSafe(Context ctx, Intent primary, Intent fallback) {
        Intent[] candidates = new Intent[]{
                primary,
                fallback,
                new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:" + ctx.getPackageName())),
                new Intent(Settings.ACTION_SETTINGS)
        };
        for (Intent candidate : candidates) {
            if (candidate == null) continue;
            try {
                candidate.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(candidate);
                return true;
            } catch (Exception ignored) {
            }
        }
        return false;
    }

    private static final String STUDIO_BASE = "https://generativelanguage.googleapis.com/v1beta";
    private static final String EXPRESS_BASE = "https://aiplatform.googleapis.com/v1beta1/publishers/google";
    private static final long MODEL_CACHE_TTL_MS = 10L * 60L * 1000L;
    private static final long OVERLOAD_COOLDOWN_MS = 3L * 60L * 1000L;
    private static final java.util.concurrent.ConcurrentHashMap<String, Long> OVERLOADED_MODELS =
            new java.util.concurrent.ConcurrentHashMap<>();
    private static final java.util.concurrent.ConcurrentHashMap<Integer, String> KEY_BASE_CACHE =
            new java.util.concurrent.ConcurrentHashMap<>();
    private static volatile List<String> cachedLiveModels = java.util.Collections.emptyList();
    private static volatile long cachedLiveModelsAtMs = 0L;
    private static volatile int cachedLiveKeyHash = 0;

    public static String sanitizeApiKey(String raw) {
        if (raw == null) {
            return "";
        }
        return raw.replaceAll("\\s+", "").replace("\u200B", "").trim();
    }

    public static String getGeminiBaseUrl(String apiKey) {
        String clean = sanitizeApiKey(apiKey);
        if (clean.isEmpty()) {
            return STUDIO_BASE;
        }
        String cached = KEY_BASE_CACHE.get(clean.hashCode());
        return cached != null ? cached : STUDIO_BASE;
    }

    public static void setGeminiBaseUrl(String apiKey, String baseUrl) {
        String clean = sanitizeApiKey(apiKey);
        if (!clean.isEmpty() && baseUrl != null && !baseUrl.isEmpty()) {
            KEY_BASE_CACHE.put(clean.hashCode(), baseUrl);
        }
    }

    public static boolean isExpressBase(String baseUrl) {
        return EXPRESS_BASE.equals(baseUrl);
    }

    public static void resetGeminiModelCache() {
        cachedLiveModels = java.util.Collections.emptyList();
        cachedLiveModelsAtMs = 0L;
        cachedLiveKeyHash = 0;
        OVERLOADED_MODELS.clear();
        KEY_BASE_CACHE.clear();
    }

    public static void markGeminiModelOverloaded(String model) {
        if (model == null || model.trim().isEmpty()) {
            return;
        }
        OVERLOADED_MODELS.put(model.trim(), System.currentTimeMillis() + OVERLOAD_COOLDOWN_MS);
    }

    public static void clearGeminiModelOverload(String model) {
        if (model != null) {
            OVERLOADED_MODELS.remove(model.trim());
        }
    }

    public static boolean isModelTemporarilyOverloaded(String model) {
        if (model == null) {
            return false;
        }
        Long until = OVERLOADED_MODELS.get(model.trim());
        if (until == null) {
            return false;
        }
        if (System.currentTimeMillis() >= until) {
            OVERLOADED_MODELS.remove(model.trim());
            return false;
        }
        return true;
    }

    public static boolean isRetryableModelStatus(int code, String message) {
        if (code == 404 || code == 429 || code == 500 || code == 502 || code == 503 || code == 504) {
            return true;
        }
        if (code == 403) {
            String low = message == null ? "" : message.toLowerCase(Locale.ROOT);
            return !low.contains("api key") && !low.contains("api_key_invalid");
        }
        return false;
    }

    public static boolean isInvalidKeyError(int code, String message) {
        if (code == 401) {
            return true;
        }
        String low = message == null ? "" : message.toLowerCase(Locale.ROOT);
        return (code == 400 || code == 403) && (low.contains("api key") || low.contains("api_key_invalid"));
    }

    public static String formatNetworkError(Exception e) {
        if (e instanceof java.net.UnknownHostException) {
            return "No internet / DNS unavailable — check Wi-Fi or mobile data.";
        }
        if (e instanceof java.net.SocketTimeoutException) {
            return "Connection timed out — retrying faster model.";
        }
        String msg = e != null ? e.getMessage() : "";
        return (msg == null || msg.trim().isEmpty()) ? "Network connection failed." : msg.trim();
    }

    public static String getPreferredGeminiModel(Context ctx) {
        if (ctx == null) {
            return "gemini-3.5-flash-lite";
        }
        SharedPreferences prefs = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        String explicit = prefs.getString(KEY_AI_MODEL, "").trim();
        if (!explicit.isEmpty() && !explicit.contains("2.0-flash") && !explicit.contains("1.5-") && !explicit.contains("2.5-flash")) {
            return explicit;
        }
        String discovered = prefs.getString(KEY_DISCOVERED_GEMINI_MODEL, "").trim();
        if (!discovered.isEmpty() && !discovered.contains("2.0-flash") && !discovered.contains("1.5-") && !discovered.contains("2.5-flash")) {
            return discovered;
        }
        return "gemini-3.5-flash-lite";
    }

    public static void saveDiscoveredGeminiModel(Context ctx, String model) {
        if (ctx == null || model == null || model.trim().isEmpty()) {
            return;
        }
        clearGeminiModelOverload(model);
        ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .edit()
                .putString(KEY_DISCOVERED_GEMINI_MODEL, model.trim())
                .apply();
    }

    public static List<String> buildGeminiCandidates(Context ctx, String apiKey) {
        return buildGeminiCandidates(ctx, apiKey, false, true);
    }

    public static List<String> buildGeminiCandidates(Context ctx, String apiKey, boolean forceRefresh, boolean preferFast) {
        String key = sanitizeApiKey(apiKey);
        java.util.LinkedHashSet<String> healthy = new java.util.LinkedHashSet<>();
        java.util.LinkedHashSet<String> cooled = new java.util.LinkedHashSet<>();

        // Benchmarked live order: 3.5-flash-lite (338-407ms), 3.1-flash-lite (264ms), flash-lite-latest (400ms).
        java.util.LinkedHashSet<String> defaults = new java.util.LinkedHashSet<>();
        defaults.add("gemini-3.5-flash-lite");
        defaults.add("gemini-3.1-flash-lite");
        defaults.add("gemini-flash-lite-latest");
        if (!preferFast) {
            defaults.add("gemini-3.8-flash");
        }
        defaults.add("gemini-helium");
        if (preferFast) {
            defaults.add("gemini-3.8-flash");
        }

        String pref = getPreferredGeminiModel(ctx);
        List<String> live = getCachedOrDiscoverGeminiModels(key, forceRefresh);

        java.util.ArrayList<String> orderedPool = new java.util.ArrayList<>();
        if (!pref.isEmpty() && !pref.contains("2.0-flash") && !pref.contains("1.5-")) {
            if (live.isEmpty() || live.contains(pref)) {
                orderedPool.add(pref);
            }
        }
        for (String d : defaults) {
            if (live.isEmpty() || live.contains(d)) {
                orderedPool.add(d);
            }
        }
        orderedPool.addAll(live);
        orderedPool.addAll(defaults);

        for (String m : orderedPool) {
            if (m == null || m.isEmpty()) continue;
            if (isModelTemporarilyOverloaded(m)) {
                cooled.add(m);
            } else {
                healthy.add(m);
            }
        }
        java.util.ArrayList<String> result = new java.util.ArrayList<>(healthy);
        result.addAll(cooled);
        return result;
    }

    private static List<String> getCachedOrDiscoverGeminiModels(String cleanKey, boolean forceRefresh) {
        if (cleanKey.isEmpty()) {
            return java.util.Collections.emptyList();
        }
        int keyHash = cleanKey.hashCode();
        long now = System.currentTimeMillis();
        if (!forceRefresh && keyHash == cachedLiveKeyHash && !cachedLiveModels.isEmpty()
                && (now - cachedLiveModelsAtMs) < MODEL_CACHE_TTL_MS) {
            return cachedLiveModels;
        }
        List<String> live = discoverGeminiModels(cleanKey);
        if (!live.isEmpty()) {
            cachedLiveModels = live;
            cachedLiveModelsAtMs = now;
            cachedLiveKeyHash = keyHash;
        }
        return live;
    }

    public static List<String> discoverGeminiModels(String rawKey) {
        List<String> discovered = new java.util.ArrayList<>();
        String key = sanitizeApiKey(rawKey);
        if (key.isEmpty()) {
            return discovered;
        }
        try {
            URL url = new URL(STUDIO_BASE + "/models?pageSize=100");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setRequestProperty("x-goog-api-key", key);
            conn.setConnectTimeout(4500);
            conn.setReadTimeout(5000);
            int code = conn.getResponseCode();
            if (code < 200 || code >= 300) {
                return discovered;
            }
            String resp = readHttpStream(conn.getInputStream());
            JSONArray models = new JSONObject(resp).optJSONArray("models");
            if (models == null) {
                return discovered;
            }
            List<String> priorityLite = new java.util.ArrayList<>();
            List<String> priorityFlash = new java.util.ArrayList<>();
            List<String> otherGen = new java.util.ArrayList<>();
            for (int i = 0; i < models.length(); i++) {
                JSONObject m = models.optJSONObject(i);
                if (m == null) continue;
                String name = m.optString("name", "").replaceFirst("^models/", "").trim();
                String low = name.toLowerCase(Locale.ROOT);
                if (name.isEmpty() || !low.startsWith("gemini-")) continue;
                if (low.contains("1.0") || low.contains("1.5") || low.contains("2.0") || low.contains("2.5-flash")) continue;
                if (low.contains("tts") || low.contains("image") || low.contains("embedding") || low.contains("embed")
                        || low.contains("live") || low.contains("transcribe") || low.contains("lyria")
                        || low.contains("omni") || low.contains("robotics") || low.contains("computer-use")
                        || low.contains("nano-banana") || low.contains("decision") || low.contains("imagen")
                        || low.contains("veo") || low.contains("aqa") || low.contains("learnlm") || low.contains("audio")) {
                    continue;
                }
                JSONArray methods = m.optJSONArray("supportedGenerationMethods");
                boolean supportsGen = false;
                if (methods != null) {
                    for (int j = 0; j < methods.length(); j++) {
                        if ("generateContent".equalsIgnoreCase(methods.optString(j))) {
                            supportsGen = true;
                            break;
                        }
                    }
                }
                if (!supportsGen) continue;
                if (low.contains("flash-lite")) {
                    priorityLite.add(name);
                } else if (low.contains("flash") || low.contains("helium")) {
                    priorityFlash.add(name);
                } else {
                    otherGen.add(name);
                }
            }
            java.util.Collections.sort(priorityLite, java.util.Collections.reverseOrder());
            java.util.Collections.sort(priorityFlash, java.util.Collections.reverseOrder());
            java.util.Collections.sort(otherGen, java.util.Collections.reverseOrder());
            discovered.addAll(priorityLite);
            discovered.addAll(priorityFlash);
            discovered.addAll(otherGen);
        } catch (Exception ignored) {
        }
        return discovered;
    }

    private static String extractGeminiError(String resp) {
        if (resp == null || resp.trim().isEmpty()) {
            return "Empty response";
        }
        try {
            JSONObject err = new JSONObject(resp).optJSONObject("error");
            if (err != null && !err.optString("message", "").isEmpty()) {
                String msg = err.optString("message").trim();
                return msg.length() > 160 ? msg.substring(0, 160) + "..." : msg;
            }
        } catch (Exception ignored) {
        }
        String flat = resp.replaceAll("\\s+", " ").trim();
        return flat.length() > 160 ? flat.substring(0, 160) + "..." : flat;
    }

    public static String testGeminiApiKey(String rawKey) {
        return testGeminiApiKey(null, rawKey);
    }

    public static String testGeminiApiKey(Context ctx, String rawKey) {
        String key = sanitizeApiKey(rawKey);
        if (key.isEmpty()) {
            return "ERROR: Enter your Gemini API key first.";
        }
        List<String> models = buildGeminiCandidates(ctx, key, true, true);
        // Probe AI Studio first; if an AQ. key returns 401/403 there, also try Vertex Express automatically.
        String[] bases = key.startsWith("AQ.")
                ? new String[]{STUDIO_BASE, EXPRESS_BASE}
                : new String[]{STUDIO_BASE};
        String lastErr = "No compatible Gemini model responded.";
        for (String base : bases) {
            int tried = 0;
            boolean sawAuthError = false;
            for (String m : models) {
                if (tried >= 5) break;
                tried++;
                long t0 = System.currentTimeMillis();
                try {
                    URL url = new URL(base + "/models/" + m + ":generateContent");
                    HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                    conn.setRequestMethod("POST");
                    conn.setRequestProperty("Content-Type", "application/json");
                    conn.setRequestProperty("x-goog-api-key", key);
                    conn.setConnectTimeout(6000);
                    conn.setReadTimeout(7000);
                    conn.setDoOutput(true);
                    JSONObject part = new JSONObject().put("text", "Reply with OK");
                    JSONObject body = new JSONObject().put("contents", new JSONArray().put(
                            new JSONObject().put("parts", new JSONArray().put(part))));
                    try (OutputStream os = conn.getOutputStream()) {
                        os.write(body.toString().getBytes(StandardCharsets.UTF_8));
                    }
                    int code = conn.getResponseCode();
                    String resp = readHttpStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
                    long ms = System.currentTimeMillis() - t0;
                    if (code >= 200 && code < 300) {
                        setGeminiBaseUrl(key, base);
                        saveDiscoveredGeminiModel(ctx, m);
                        String surf = isExpressBase(base) ? "Express" : "AI Studio";
                        return "OK: Key valid (" + surf + ") · " + m + " (" + ms + " ms)";
                    }
                    String msg = extractGeminiError(resp);
                    if (code == 503 || code == 429) {
                        markGeminiModelOverloaded(m);
                    }
                    lastErr = "ERROR (HTTP " + code + " on " + m + "): " + msg;
                    if (isInvalidKeyError(code, msg) || code == 403) {
                        sawAuthError = true;
                        break;
                    }
                    if (!isRetryableModelStatus(code, msg)) {
                        return lastErr;
                    }
                } catch (java.net.UnknownHostException uhe) {
                    return "ERROR: " + formatNetworkError(uhe);
                } catch (Exception e) {
                    markGeminiModelOverloaded(m);
                    lastErr = "ERROR (" + m + "): " + formatNetworkError(e);
                }
            }
            if (!sawAuthError) {
                break;
            }
        }
        return lastErr;
    }

    public static String launchAppByName(Context ctx, String query) {
        PackageManager pm = ctx.getPackageManager();
        String target = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
        String alias = APP_ALIASES.get(target);

        Intent launcherQuery = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        List<android.content.pm.ResolveInfo> launchables = pm.queryIntentActivities(launcherQuery, 0);

        String bestPkg = null;
        String bestLabel = "";
        int bestScore = 0;

        for (android.content.pm.ResolveInfo ri : launchables) {
            if (ri.activityInfo == null) continue;
            String pkg = ri.activityInfo.packageName;
            String label = ri.loadLabel(pm).toString();
            String lLow = label.toLowerCase(Locale.ROOT);
            String pLow = pkg.toLowerCase(Locale.ROOT);

            int score = 0;
            if (alias != null && (pLow.equals(alias) || pLow.contains(alias))) {
                score = 100;
            } else if (lLow.equals(target)) {
                score = 95;
            } else if (lLow.startsWith(target)) {
                score = 75;
            } else if (pLow.endsWith("." + target)) {
                score = 65;
            } else if (lLow.contains(target)) {
                score = 45;
            } else if (pLow.contains(target)) {
                score = 30;
            }

            if (score > bestScore) {
                bestScore = score;
                bestPkg = pkg;
                bestLabel = label;
            }
        }
        if (bestPkg != null) {
            Intent launch = pm.getLaunchIntentForPackage(bestPkg);
            if (launch != null) {
                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED);
                ctx.startActivity(launch);
                return "Launched " + bestLabel + " (" + bestPkg + ").";
            }
        }
        return "No launchable app found matching '" + query + "'.";
    }

    public static JSONArray listInstalledApps(Context ctx) {
        PackageManager pm = ctx.getPackageManager();
        JSONArray arr = new JSONArray();
        for (ApplicationInfo app : pm.getInstalledApplications(0)) {
            if (pm.getLaunchIntentForPackage(app.packageName) != null) {
                try {
                    arr.put(new JSONObject()
                            .put("label", pm.getApplicationLabel(app).toString())
                            .put("package", app.packageName));
                } catch (Exception ignored) {
                }
            }
        }
        return arr;
    }

    private static String searchDuckDuckGo(String query) {
        try {
            URL url = new URL("https://api.duckduckgo.com/?q=" + URLEncoder.encode(query, "UTF-8") + "&format=json&no_html=1");
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestProperty("User-Agent", "VICTOR-Android/5.2");
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(8000);
            BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
            JSONObject obj = new JSONObject(sb.toString());
            String abst = obj.optString("AbstractText", "").trim();
            if (!abst.isEmpty()) {
                return obj.optString("Heading", query) + ": " + abst + " (" + obj.optString("AbstractURL", "") + ")";
            }
            JSONArray related = obj.optJSONArray("RelatedTopics");
            if (related != null && related.length() > 0) {
                StringBuilder out = new StringBuilder("Search Results for '" + query + "':\n");
                for (int i = 0; i < Math.min(4, related.length()); i++) {
                    JSONObject item = related.optJSONObject(i);
                    if (item != null && item.has("Text")) {
                        out.append("• ").append(item.optString("Text")).append("\n");
                    }
                }
                return out.toString().trim();
            }
            return "No instant summary found for '" + query + "'.";
        } catch (Exception e) {
            return "Web search error: " + e.getMessage();
        }
    }

    private static String fetchWebText(String rawUrl) {
        try {
            HttpURLConnection conn = (HttpURLConnection) new URL(rawUrl).openConnection();
            conn.setRequestProperty("User-Agent", "VICTOR-Android/5.2");
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(10000);
            BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null && sb.length() < 12000) {
                sb.append(line).append(" ");
            }
            String stripped = sb.toString().replaceAll("<script[^>]*>.*?</script>", " ")
                    .replaceAll("<style[^>]*>.*?</style>", " ")
                    .replaceAll("<[^>]+>", " ")
                    .replaceAll("\\s+", " ").trim();
            return stripped.length() > 1200 ? stripped.substring(0, 1200) + "..." : stripped;
        } catch (Exception e) {
            return "Page fetch error: " + e.getMessage();
        }
    }

    private static String sendToPcBridge(Context ctx, String command) {
        SharedPreferences prefs = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        String baseUrl = prefs.getString(KEY_PC_BRIDGE_URL, "http://127.0.0.1:8080").trim();
        try {
            URL url = new URL(baseUrl.replaceAll("/+$", "") + "/command?q=" + URLEncoder.encode(command, "UTF-8"));
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(8000);
            BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream(), StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder();
            String ln;
            while ((ln = br.readLine()) != null) {
                sb.append(ln);
            }
            return "PC Bridge response: " + sb.toString();
        } catch (Exception e) {
            return "PC Bridge unreachable at " + baseUrl + " (" + e.getMessage() + ").";
        }
    }

    public static String queryGemini(Context ctx, VictorVaultDb vault, String prompt) {
        SharedPreferences prefs = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        String provider = prefs.getString(KEY_AI_PROVIDER, "gemini").trim().toLowerCase(Locale.ROOT);
        String apiKey = sanitizeApiKey(prefs.getString(KEY_AI_API_KEY, ""));
        if (apiKey.isEmpty()) {
            apiKey = sanitizeApiKey(prefs.getString(KEY_GEMINI_API_KEY, ""));
        }
        String customEndpoint = prefs.getString(KEY_AI_ENDPOINT, "").trim();
        String model = prefs.getString(KEY_AI_MODEL, "").trim();

        if (!"ollama".equals(provider) && apiKey.isEmpty()) {
            return "No API key saved yet. Tap SETUP -> API Key & Test, paste your Gemini API key, tap Test Key, then Save Key.";
        }
        if (!"ollama".equals(provider) && !isNetworkAvailable(ctx)) {
            return "Offline mode — no internet connection. Local phone commands & system properties still work (e.g. battery, system properties, flashlight, open app, volume, brightness).";
        }

        List<String> rules = vault.queryItems("rule", "", 5);
        List<String> facts = vault.queryItems("fact", "", 5);
        String systemPrompt = "You are VICTOR (Virtual Intelligence Created to Outsmart Reality), a robotic autonomous AI Assistant running natively on Android. "
                + "Address user concisely as Sir. STRICT GROUNDING: NEVER invent, fabricate, or pretend device telemetry, notifications, files, PC outputs, or live prices. "
                + "If you need a device or PC action executed instead of guessing, reply cleanly with either [[LOCAL_CMD:<command>]] or [[PC_CHAT:<prompt>]]. "
                + "Verified Device Telemetry: " + getTelemetry(ctx).toString()
                + "\nPaired PC Status: " + VictorPcLinkClient.getPairedLabel(ctx)
                + "\nRules: " + rules + "\nFacts: " + facts;

        try {
            String reply;
            if ("gemini".equals(provider) && customEndpoint.isEmpty()) {
                List<String> candidates = buildGeminiCandidates(ctx, apiKey, false, true);
                String primaryBase = getGeminiBaseUrl(apiKey);
                String[] bases = (apiKey.startsWith("AQ.") && STUDIO_BASE.equals(primaryBase))
                        ? new String[]{STUDIO_BASE, EXPRESS_BASE}
                        : new String[]{primaryBase};
                String lastErr = "Gemini API error: No compatible model responded.";
                reply = null;
                for (String base : bases) {
                    int tried = 0;
                    boolean sawAuthError = false;
                    for (String gemModel : candidates) {
                        if (tried >= 5) break;
                        tried++;
                        try {
                            URL url = new URL(base + "/models/" + gemModel + ":generateContent");
                            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                            conn.setRequestMethod("POST");
                            conn.setRequestProperty("Content-Type", "application/json");
                            conn.setRequestProperty("x-goog-api-key", apiKey);
                            conn.setConnectTimeout(6000);
                            conn.setReadTimeout(10000);
                            conn.setDoOutput(true);
                            JSONObject part = new JSONObject().put("text", systemPrompt + "\nUser prompt: " + prompt);
                            JSONObject body = new JSONObject().put("contents", new JSONArray().put(
                                    new JSONObject().put("parts", new JSONArray().put(part))));
                            try (OutputStream os = conn.getOutputStream()) {
                                os.write(body.toString().getBytes(StandardCharsets.UTF_8));
                            }
                            int code = conn.getResponseCode();
                            String resp = readHttpStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
                            if (code >= 200 && code < 300) {
                                setGeminiBaseUrl(apiKey, base);
                                saveDiscoveredGeminiModel(ctx, gemModel);
                                reply = new JSONObject(resp).getJSONArray("candidates")
                                        .getJSONObject(0).getJSONObject("content").getJSONArray("parts")
                                        .getJSONObject(0).getString("text").trim();
                                break;
                            }
                            String msg = extractGeminiError(resp);
                            if (code == 503 || code == 429) {
                                markGeminiModelOverloaded(gemModel);
                            }
                            lastErr = "Gemini API error (" + code + " on " + gemModel + "): " + msg;
                            if (isInvalidKeyError(code, msg) || code == 403) {
                                sawAuthError = true;
                                break;
                            }
                            if (!isRetryableModelStatus(code, msg)) {
                                return lastErr;
                            }
                        } catch (java.net.UnknownHostException uhe) {
                            return "AI Network error: " + formatNetworkError(uhe);
                        } catch (Exception e) {
                            markGeminiModelOverloaded(gemModel);
                            lastErr = "Gemini network error (" + gemModel + "): " + formatNetworkError(e);
                        }
                    }
                    if (reply != null || !sawAuthError) {
                        break;
                    }
                }
                if (reply == null) {
                    return lastErr;
                }
            } else {
                String ep = customEndpoint;
                String usedModel = model;
                if (ep.isEmpty()) {
                    switch (provider) {
                        case "openrouter":
                            ep = "https://openrouter.ai/api/v1/chat/completions";
                            if (usedModel.isEmpty()) usedModel = "openrouter/free";
                            break;
                        case "groq":
                            ep = "https://api.groq.com/openai/v1/chat/completions";
                            if (usedModel.isEmpty()) usedModel = "llama-3.3-70b-versatile";
                            break;
                        case "ollama":
                            ep = "http://127.0.0.1:11434/v1/chat/completions";
                            if (usedModel.isEmpty()) usedModel = "llama3.2";
                            break;
                        default:
                            ep = "https://api.openai.com/v1/chat/completions";
                            if (usedModel.isEmpty()) usedModel = "gpt-4o-mini";
                            break;
                    }
                } else if ("ollama".equals(provider) && !ep.endsWith("/chat/completions") && !ep.endsWith("/api/chat")) {
                    ep = ep.replaceAll("/+$", "") + "/v1/chat/completions";
                }
                URL url = new URL(ep);
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                if (!apiKey.isEmpty()) {
                    conn.setRequestProperty("Authorization", "Bearer " + apiKey);
                }
                conn.setConnectTimeout(8000);
                conn.setReadTimeout(25000);
                conn.setDoOutput(true);
                JSONArray msgs = new JSONArray()
                        .put(new JSONObject().put("role", "system").put("content", systemPrompt))
                        .put(new JSONObject().put("role", "user").put("content", prompt));
                JSONObject body = new JSONObject()
                        .put("model", usedModel.isEmpty() ? "gpt-4o-mini" : usedModel)
                        .put("messages", msgs);
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
                int code = conn.getResponseCode();
                String resp = readHttpStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
                if (code < 200 || code >= 300) {
                    return provider.toUpperCase(Locale.ROOT) + " API error (" + code + "): " + resp;
                }
                JSONObject j = new JSONObject(resp);
                if (j.has("choices")) {
                    reply = j.getJSONArray("choices").getJSONObject(0).getJSONObject("message").getString("content").trim();
                } else if (j.has("message")) {
                    reply = j.getJSONObject("message").getString("content").trim();
                } else {
                    reply = resp;
                }
            }

            java.util.regex.Matcher lm = java.util.regex.Pattern.compile("\\[\\[LOCAL_CMD:([^\\]]+)\\]\\]").matcher(reply);
            if (lm.find()) {
                String innerCmd = lm.group(1).trim();
                if (!innerCmd.equalsIgnoreCase(prompt)) {
                    return executeNaturalCommand(ctx, innerCmd);
                }
            }
            java.util.regex.Matcher pm = java.util.regex.Pattern.compile("\\[\\[PC_CHAT:([^\\]]+)\\]\\]").matcher(reply);
            if (pm.find()) {
                return VictorPcLinkClient.askPcVictor(ctx, pm.group(1).trim());
            }
            return reply;
        } catch (Exception e) {
            return "AI Network/API error (" + provider + "): " + e.getMessage();
        }
    }

    private static String readHttpStream(java.io.InputStream is) throws Exception {
        if (is == null) return "";
        BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8));
        StringBuilder resp = new StringBuilder();
        String line;
        while ((line = br.readLine()) != null) {
            resp.append(line);
        }
        return resp.toString();
    }
}
