package com.victor.assistant;

import android.app.ActivityManager;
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
import android.provider.ContactsContract;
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
import java.util.List;
import java.util.Locale;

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

    private VictorAssistantCore() {
    }

    public static JSONObject getTelemetry(Context ctx) {
        JSONObject info = new JSONObject();
        try {
            BatteryManager bm = (BatteryManager) ctx.getSystemService(Context.BATTERY_SERVICE);
            int battery = bm != null ? bm.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) : -1;
            info.put("device", Build.MANUFACTURER + " " + Build.MODEL);
            info.put("android_version", Build.VERSION.RELEASE);
            info.put("sdk_int", Build.VERSION.SDK_INT);
            info.put("battery_percent", battery);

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

            info.put("accessibility_active", VictorAccessibilityService.getInstance() != null);
            info.put("notification_listener_active", VictorNotificationService.getInstance() != null);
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

    private static int readAndroidCpuPercent() {
        try (java.io.RandomAccessFile f1 = new java.io.RandomAccessFile("/proc/stat", "r")) {
            String[] a = f1.readLine().trim().split("\\s+");
            long idle1 = Long.parseLong(a[4]);
            long tot1 = Long.parseLong(a[1]) + Long.parseLong(a[2]) + Long.parseLong(a[3]) + idle1;
            Thread.sleep(120);
            try (java.io.RandomAccessFile f2 = new java.io.RandomAccessFile("/proc/stat", "r")) {
                String[] b = f2.readLine().trim().split("\\s+");
                long idle2 = Long.parseLong(b[4]);
                long tot2 = Long.parseLong(b[1]) + Long.parseLong(b[2]) + Long.parseLong(b[3]) + idle2;
                long dt = Math.max(1L, tot2 - tot1);
                return (int) Math.max(0, Math.min(100, Math.round(100.0 * (dt - (idle2 - idle1)) / dt)));
            }
        } catch (Exception ignored) {
            return 0;
        }
    }

    public static String executeNaturalCommand(Context ctx, String rawInput) {
        String text = rawInput == null ? "" : rawInput.trim();
        if (text.isEmpty()) {
            return "Please enter or speak a command.";
        }
        String lower = text.toLowerCase(Locale.ROOT);
        VictorVaultDb vault = new VictorVaultDb(ctx);

        // 1. Hardware: Flashlight / Torch
        if (lower.contains("flashlight") || lower.contains("torch")) {
            return setFlashlight(ctx, !lower.contains("off"));
        }

        // 2. Navigation & System UI Automation (Accessibility)
        if (lower.equals("home") || lower.contains("go home")) {
            return triggerAccessibilityAction("home", "Returned to Home screen.");
        }
        if (lower.equals("back") || lower.contains("go back")) {
            return triggerAccessibilityAction("back", "Navigated Back.");
        }
        if (lower.contains("recent")) {
            return triggerAccessibilityAction("recents", "Opened Recent Apps.");
        }
        if (lower.contains("screenshot") || lower.contains("capture screen")) {
            return triggerAccessibilityAction("screenshot", "Captured smartphone screenshot.");
        }
        if (lower.contains("lock screen") || lower.equals("lock phone")) {
            return triggerAccessibilityAction("lock", "Locked phone screen.");
        }
        if (lower.contains("quick settings")) {
            return triggerAccessibilityAction("quick_settings", "Opened Quick Settings panel.");
        }
        if (lower.equals("ui tree") || lower.contains("inspect screen")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null ? acc.dumpUiTreeJson() : "Enable VICTOR System Automation in Accessibility Settings.";
        }
        if (lower.contains("notification") && (lower.contains("read") || lower.contains("check") || lower.contains("list"))) {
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
        if (lower.contains("show notification")) {
            return triggerAccessibilityAction("notifications", "Expanded Notification shade.");
        }

        // 3. Hardware Settings, Volume & Media Keys
        if (lower.contains("wifi") || lower.contains("wi-fi")) {
            Intent panel = new Intent(Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                    ? Settings.Panel.ACTION_WIFI
                    : Settings.ACTION_WIFI_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            ctx.startActivity(panel);
            return "Opened Android Wi-Fi settings panel.";
        }
        if (lower.contains("bluetooth")) {
            ctx.startActivity(new Intent(Settings.ACTION_BLUETOOTH_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened Bluetooth settings.";
        }
        if (lower.contains("display settings") || lower.contains("brightness")) {
            ctx.startActivity(new Intent(Settings.ACTION_DISPLAY_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
            return "Opened Display & Brightness settings.";
        }
        if (lower.contains("volume")) {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                if (lower.contains("mute") || lower.contains("silent")) {
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_MUTE, AudioManager.FLAG_SHOW_UI);
                    return "Muted media audio.";
                } else if (lower.contains("up") || lower.contains("raise") || lower.contains("louder")) {
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_RAISE, AudioManager.FLAG_SHOW_UI);
                    return "Raised media volume.";
                } else if (lower.contains("down") || lower.contains("lower")) {
                    am.adjustStreamVolume(AudioManager.STREAM_MUSIC, AudioManager.ADJUST_LOWER, AudioManager.FLAG_SHOW_UI);
                    return "Lowered media volume.";
                }
            }
        }
        if (lower.equals("play") || lower.equals("pause") || lower.contains("play pause") || lower.contains("next track") || lower.contains("previous track")) {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) {
                int code = lower.contains("next") ? KeyEvent.KEYCODE_MEDIA_NEXT
                        : (lower.contains("previous") ? KeyEvent.KEYCODE_MEDIA_PREVIOUS : KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE);
                am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_DOWN, code));
                am.dispatchMediaKeyEvent(new KeyEvent(KeyEvent.ACTION_UP, code));
                return "Dispatched media control key (" + code + ").";
            }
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

        // 6. Calling, SMS Composer & Alarms
        if (lower.startsWith("call ")) {
            return placeCall(ctx, text.substring(5).trim());
        }
        if ((lower.startsWith("sms ") || lower.startsWith("text ")) && text.contains(":")) {
            int colon = text.indexOf(':');
            String dest = text.substring(text.indexOf(' ') + 1, colon).trim();
            String msg = text.substring(colon + 1).trim();
            return composeSms(ctx, dest, msg);
        }
        if (lower.contains("alarm") && text.matches(".*\\b\\d{1,2}:\\d{2}\\b.*")) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\b(\\d{1,2}):(\\d{2})\\b").matcher(text);
            if (m.find()) {
                int hour = Integer.parseInt(m.group(1));
                int min = Integer.parseInt(m.group(2));
                Intent alarm = new Intent(AlarmClock.ACTION_SET_ALARM)
                        .putExtra(AlarmClock.EXTRA_HOUR, hour)
                        .putExtra(AlarmClock.EXTRA_MINUTES, min)
                        .putExtra(AlarmClock.EXTRA_MESSAGE, "VICTOR Alarm")
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(alarm);
                return String.format(Locale.US, "Scheduled alarm for %02d:%02d.", hour, min);
            }
        }
        if (lower.contains("timer") && text.matches(".*\\b\\d+\\b.*")) {
            java.util.regex.Matcher m = java.util.regex.Pattern.compile("\\b(\\d+)\\b").matcher(text);
            if (m.find()) {
                int val = Integer.parseInt(m.group(1));
                int secs = lower.contains("minute") ? val * 60 : val;
                Intent timer = new Intent(AlarmClock.ACTION_SET_TIMER)
                        .putExtra(AlarmClock.EXTRA_LENGTH, secs)
                        .putExtra(AlarmClock.EXTRA_MESSAGE, "VICTOR Timer")
                        .putExtra(AlarmClock.EXTRA_SKIP_UI, false)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(timer);
                return "Started countdown timer for " + secs + "s.";
            }
        }

        // 7. Tap UI control, Scroll/Swipe, Clipboard & Open Android App
        if (lower.contains("scroll down")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.swipe(500f, 1500f, 500f, 500f, 280) ? "Scrolled down." : "Enable VICTOR System Automation to scroll.";
        }
        if (lower.contains("scroll up")) {
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            return acc != null && acc.swipe(500f, 500f, 500f, 1500f, 280) ? "Scrolled up." : "Enable VICTOR System Automation to scroll.";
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
            String label = text.substring(text.indexOf(' ') + 1).trim();
            VictorAccessibilityService acc = VictorAccessibilityService.getInstance();
            if (acc == null) {
                return "Enable VICTOR System Automation in Accessibility Settings to tap controls.";
            }
            return acc.clickNodeByText(label)
                    ? "Tapped UI control matching '" + label + "'."
                    : "No clickable control found matching '" + label + "'.";
        }
        if (lower.startsWith("open ") || lower.startsWith("launch ")) {
            return launchAppByName(ctx, text.substring(text.indexOf(' ') + 1).trim());
        }

        // 8. Web Search & Public Web Fetch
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

    public static String launchAppByName(Context ctx, String query) {
        PackageManager pm = ctx.getPackageManager();
        List<ApplicationInfo> apps = pm.getInstalledApplications(0);
        String target = query.toLowerCase(Locale.ROOT);
        for (ApplicationInfo app : apps) {
            String label = pm.getApplicationLabel(app).toString();
            if (label.toLowerCase(Locale.ROOT).contains(target) || app.packageName.toLowerCase(Locale.ROOT).contains(target)) {
                Intent launch = pm.getLaunchIntentForPackage(app.packageName);
                if (launch != null) {
                    launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    ctx.startActivity(launch);
                    return "Launched " + label + " (" + app.packageName + ").";
                }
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
            conn.setRequestProperty("User-Agent", "VICTOR-Android/4.0");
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
            conn.setRequestProperty("User-Agent", "VICTOR-Android/4.0");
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
        String apiKey = prefs.getString(KEY_AI_API_KEY, "").trim();
        if (apiKey.isEmpty()) {
            apiKey = prefs.getString(KEY_GEMINI_API_KEY, "").trim();
        }
        String customEndpoint = prefs.getString(KEY_AI_ENDPOINT, "").trim();
        String model = prefs.getString(KEY_AI_MODEL, "").trim();

        if (!"ollama".equals(provider) && apiKey.isEmpty()) {
            return "No AI API key configured yet. Tap 'SETUP' at the top-right to configure Gemini, OpenRouter, Groq, OpenAI, or your local/LAN Ollama URL — OR use built-in Android commands (open <app>, flashlight on, scan 127.0.0.1, security report, pair pc <url> <code>, learn <fact>, add lead <client>: <scope>: <usd>).";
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
                String gemModel = model.isEmpty() ? "gemini-2.5-flash" : model;
                URL url = new URL("https://generativelanguage.googleapis.com/v1beta/models/" + gemModel + ":generateContent?key=" + apiKey);
                HttpURLConnection conn = (HttpURLConnection) url.openConnection();
                conn.setRequestMethod("POST");
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setConnectTimeout(8000);
                conn.setReadTimeout(20000);
                conn.setDoOutput(true);
                JSONObject part = new JSONObject().put("text", systemPrompt + "\nUser prompt: " + prompt);
                JSONObject body = new JSONObject().put("contents", new JSONArray().put(
                        new JSONObject().put("parts", new JSONArray().put(part))));
                try (OutputStream os = conn.getOutputStream()) {
                    os.write(body.toString().getBytes(StandardCharsets.UTF_8));
                }
                int code = conn.getResponseCode();
                String resp = readHttpStream(code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream());
                if (code < 200 || code >= 300) {
                    return "Gemini API error (" + code + "): " + resp;
                }
                reply = new JSONObject(resp).getJSONArray("candidates")
                        .getJSONObject(0).getJSONObject("content").getJSONArray("parts")
                        .getJSONObject(0).getString("text").trim();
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
