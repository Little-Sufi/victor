package com.victor.assistant;

import android.app.Notification;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.LinkedList;

public class VictorNotificationService extends NotificationListenerService {
    private static final int MAX_ITEMS = 25;
    private static final LinkedList<JSONObject> recent = new LinkedList<>();
    private static volatile VictorNotificationService instance;

    public static VictorNotificationService getInstance() {
        return instance;
    }

    @Override
    public void onListenerConnected() {
        super.onListenerConnected();
        instance = this;
        try {
            StatusBarNotification[] active = getActiveNotifications();
            if (active != null) {
                for (StatusBarNotification sbn : active) {
                    record(sbn);
                }
            }
        } catch (Exception ignored) {
        }
    }

    @Override
    public void onListenerDisconnected() {
        instance = null;
        super.onListenerDisconnected();
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        record(sbn);
    }

    private synchronized void record(StatusBarNotification sbn) {
        if (sbn == null || sbn.getNotification() == null) {
            return;
        }
        try {
            Bundle extras = sbn.getNotification().extras;
            String title = extras != null ? String.valueOf(extras.getCharSequence(Notification.EXTRA_TITLE, "")) : "";
            String text = extras != null ? String.valueOf(extras.getCharSequence(Notification.EXTRA_TEXT, "")) : "";
            if (title.isEmpty() && text.isEmpty()) {
                return;
            }
            JSONObject obj = new JSONObject();
            obj.put("package", sbn.getPackageName());
            obj.put("title", title);
            obj.put("text", text);
            obj.put("post_time", sbn.getPostTime());
            recent.addFirst(obj);
            while (recent.size() > MAX_ITEMS) {
                recent.removeLast();
            }
            VictorMobileAutopilot.analyzeIncomingNotification(this, sbn.getPackageName(), title, text);
        } catch (Exception ignored) {
        }
    }

    public static synchronized JSONArray getRecentArray() {
        JSONArray arr = new JSONArray();
        for (JSONObject item : recent) {
            arr.put(item);
        }
        return arr;
    }
}
