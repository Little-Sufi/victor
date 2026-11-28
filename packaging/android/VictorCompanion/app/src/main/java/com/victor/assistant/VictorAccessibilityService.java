package com.victor.assistant;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Build;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import org.json.JSONArray;
import org.json.JSONObject;

public class VictorAccessibilityService extends AccessibilityService {
    private static volatile VictorAccessibilityService instance;

    public static VictorAccessibilityService getInstance() {
        return instance;
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        instance = this;
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
    }

    @Override
    public void onInterrupt() {
    }

    @Override
    public boolean onUnbind(android.content.Intent intent) {
        instance = null;
        return super.onUnbind(intent);
    }

    public boolean tapAt(float x, float y) {
        Path path = new Path();
        path.moveTo(x, y);
        GestureDescription.StrokeDescription stroke = new GestureDescription.StrokeDescription(path, 0, 60);
        GestureDescription gesture = new GestureDescription.Builder().addStroke(stroke).build();
        return dispatchGesture(gesture, null, null);
    }

    public boolean swipe(float x1, float y1, float x2, float y2, long durationMs) {
        Path path = new Path();
        path.moveTo(x1, y1);
        path.lineTo(x2, y2);
        GestureDescription.StrokeDescription stroke =
                new GestureDescription.StrokeDescription(path, 0, Math.max(80, durationMs));
        GestureDescription gesture = new GestureDescription.Builder().addStroke(stroke).build();
        return dispatchGesture(gesture, null, null);
    }

    public boolean clickNodeByText(String targetText) {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null || targetText == null || targetText.trim().isEmpty()) {
            return false;
        }
        java.util.List<AccessibilityNodeInfo> nodes = root.findAccessibilityNodeInfosByText(targetText.trim());
        if (nodes == null) {
            return false;
        }
        for (AccessibilityNodeInfo node : nodes) {
            AccessibilityNodeInfo cur = node;
            while (cur != null) {
                if (cur.isClickable()) {
                    return cur.performAction(AccessibilityNodeInfo.ACTION_CLICK);
                }
                cur = cur.getParent();
            }
        }
        return false;
    }

    public String dumpUiTreeJson() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            return "{\"status\":\"unavailable\",\"nodes\":[]}";
        }
        JSONArray nodes = new JSONArray();
        collectNodes(root, nodes, 0);
        JSONObject out = new JSONObject();
        try {
            out.put("status", "ok");
            out.put("package", root.getPackageName() != null ? root.getPackageName().toString() : "");
            out.put("count", nodes.length());
            out.put("nodes", nodes);
        } catch (Exception ignored) {
        }
        return out.toString();
    }

    private void collectNodes(AccessibilityNodeInfo node, JSONArray out, int depth) {
        if (node == null || out.length() >= 80 || depth > 14) {
            return;
        }
        try {
            CharSequence text = node.getText();
            CharSequence desc = node.getContentDescription();
            if ((text != null && text.length() > 0) || (desc != null && desc.length() > 0) || node.isClickable()) {
                Rect r = new Rect();
                node.getBoundsInScreen(r);
                JSONObject obj = new JSONObject();
                obj.put("text", text != null ? text.toString() : "");
                obj.put("desc", desc != null ? desc.toString() : "");
                obj.put("clickable", node.isClickable());
                obj.put("cx", r.centerX());
                obj.put("cy", r.centerY());
                out.put(obj);
            }
            for (int i = 0; i < node.getChildCount(); i++) {
                collectNodes(node.getChild(i), out, depth + 1);
            }
        } catch (Exception ignored) {
        }
    }

    public boolean triggerGlobal(String action) {
        String norm = action == null ? "" : action.trim().toLowerCase();
        switch (norm) {
            case "back":
                return performGlobalAction(GLOBAL_ACTION_BACK);
            case "home":
                return performGlobalAction(GLOBAL_ACTION_HOME);
            case "recents":
                return performGlobalAction(GLOBAL_ACTION_RECENTS);
            case "notifications":
                return performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS);
            case "quick_settings":
                return performGlobalAction(GLOBAL_ACTION_QUICK_SETTINGS);
            case "power_dialog":
                return performGlobalAction(GLOBAL_ACTION_POWER_DIALOG);
            case "lock":
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    return performGlobalAction(GLOBAL_ACTION_LOCK_SCREEN);
                }
                return false;
            case "screenshot":
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    return performGlobalAction(GLOBAL_ACTION_TAKE_SCREENSHOT);
                }
                return false;
            default:
                return false;
        }
    }
}
