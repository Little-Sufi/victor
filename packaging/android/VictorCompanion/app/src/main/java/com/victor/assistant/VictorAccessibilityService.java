package com.victor.assistant;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Path;
import android.graphics.Rect;
import android.os.Build;
import android.os.Bundle;
import android.util.DisplayMetrics;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.List;
import java.util.Locale;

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

    public boolean longPressAt(float x, float y) {
        Path path = new Path();
        path.moveTo(x, y);
        GestureDescription.StrokeDescription stroke = new GestureDescription.StrokeDescription(path, 0, 650);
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

    public boolean swipeDirection(String direction) {
        DisplayMetrics dm = getResources().getDisplayMetrics();
        float w = Math.max(320f, dm.widthPixels);
        float h = Math.max(480f, dm.heightPixels);
        String dir = direction == null ? "" : direction.trim().toLowerCase(Locale.ROOT);
        switch (dir) {
            case "down":
                // Scroll content down: finger moves bottom -> top.
                return swipe(w * 0.5f, h * 0.78f, w * 0.5f, h * 0.24f, 280);
            case "up":
                // Scroll content up: finger moves top -> bottom.
                return swipe(w * 0.5f, h * 0.26f, w * 0.5f, h * 0.78f, 280);
            case "left":
                return swipe(w * 0.84f, h * 0.5f, w * 0.16f, h * 0.5f, 260);
            case "right":
                return swipe(w * 0.16f, h * 0.5f, w * 0.84f, h * 0.5f, 260);
            default:
                return false;
        }
    }

    public boolean clickNodeByText(String targetText) {
        return performActionOnMatchingNode(targetText, false);
    }

    public boolean longPressNodeByText(String targetText) {
        return performActionOnMatchingNode(targetText, true);
    }

    private AccessibilityNodeInfo getBestAppRoot() {
        AccessibilityNodeInfo active = getRootInActiveWindow();
        if (active != null && active.getPackageName() != null) {
            String pkg = active.getPackageName().toString();
            if (!isIgnoredPackage(pkg)) {
                return active;
            }
        }
        try {
            List<android.view.accessibility.AccessibilityWindowInfo> windows = getWindows();
            if (windows != null) {
                AccessibilityNodeInfo fallback = null;
                for (android.view.accessibility.AccessibilityWindowInfo w : windows) {
                    if (w == null || w.getType() != android.view.accessibility.AccessibilityWindowInfo.TYPE_APPLICATION) {
                        continue;
                    }
                    AccessibilityNodeInfo root = w.getRoot();
                    if (root == null) {
                        continue;
                    }
                    String pkg = root.getPackageName() != null ? root.getPackageName().toString() : "";
                    if (isIgnoredPackage(pkg)) {
                        continue;
                    }
                    if (w.isFocused() || w.isActive()) {
                        return root;
                    }
                    if (fallback == null) {
                        fallback = root;
                    }
                }
                if (fallback != null) {
                    return fallback;
                }
            }
        } catch (Exception ignored) {
        }
        return active;
    }

    private boolean isIgnoredPackage(String pkg) {
        if (pkg == null) {
            return false;
        }
        String low = pkg.toLowerCase(Locale.ROOT);
        return low.equals(getPackageName().toLowerCase(Locale.ROOT))
                || low.contains("inputmethod")
                || low.contains("latinime")
                || low.contains("honeyboard")
                || low.equals("com.android.systemui");
    }

    private boolean performActionOnMatchingNode(String targetText, boolean longClick) {
        AccessibilityNodeInfo root = getBestAppRoot();
        if (root == null || targetText == null || targetText.trim().isEmpty()) {
            return false;
        }
        String needle = targetText.trim();
        int action = longClick ? AccessibilityNodeInfo.ACTION_LONG_CLICK : AccessibilityNodeInfo.ACTION_CLICK;

        List<AccessibilityNodeInfo> nodes = root.findAccessibilityNodeInfosByText(needle);
        if (nodes != null) {
            for (AccessibilityNodeInfo node : nodes) {
                if (invokeNodeOrParent(node, action, longClick)) {
                    return true;
                }
            }
        }
        // Fallback: match text or contentDescription case-insensitively across the active window.
        AccessibilityNodeInfo matched = findNodeFuzzy(root, needle.toLowerCase(Locale.ROOT), 0);
        return matched != null && invokeNodeOrParent(matched, action, longClick);
    }

    private boolean invokeNodeOrParent(AccessibilityNodeInfo node, int action, boolean longClick) {
        AccessibilityNodeInfo cur = node;
        while (cur != null) {
            if ((longClick && cur.isLongClickable()) || (!longClick && cur.isClickable())) {
                return cur.performAction(action);
            }
            cur = cur.getParent();
        }
        // Last resort: dispatch a coordinate gesture at node bounds center.
        Rect r = new Rect();
        node.getBoundsInScreen(r);
        if (r.width() > 0 && r.height() > 0) {
            return longClick ? longPressAt(r.centerX(), r.centerY()) : tapAt(r.centerX(), r.centerY());
        }
        return false;
    }

    private AccessibilityNodeInfo findNodeFuzzy(AccessibilityNodeInfo node, String needleLower, int depth) {
        if (node == null || depth > 18) {
            return null;
        }
        CharSequence t = node.getText();
        CharSequence d = node.getContentDescription();
        if (t != null && t.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
            return node;
        }
        if (d != null && d.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
            return node;
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo hit = findNodeFuzzy(node.getChild(i), needleLower, depth + 1);
            if (hit != null) {
                return hit;
            }
        }
        return null;
    }

    public boolean typeText(String text) {
        AccessibilityNodeInfo root = getBestAppRoot();
        if (root == null || text == null) {
            return false;
        }
        AccessibilityNodeInfo target = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (target == null || !target.isEditable()) {
            target = root.findFocus(AccessibilityNodeInfo.FOCUS_ACCESSIBILITY);
        }
        if (target == null || !target.isEditable()) {
            target = findFirstEditable(root, 0);
        }
        if (target == null) {
            return false;
        }
        Bundle args = new Bundle();
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
        target.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
        return target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args);
    }

    public boolean pressEnter() {
        AccessibilityNodeInfo root = getBestAppRoot();
        if (root == null) {
            return false;
        }
        AccessibilityNodeInfo target = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (target == null) {
            target = findFirstEditable(root, 0);
        }
        if (target == null) {
            return false;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            return target.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId());
        }
        return target.performAction(AccessibilityNodeInfo.ACTION_CLICK);
    }

    private AccessibilityNodeInfo findFirstEditable(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 18) {
            return null;
        }
        if (node.isEditable() && node.isVisibleToUser()) {
            return node;
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo hit = findFirstEditable(node.getChild(i), depth + 1);
            if (hit != null) {
                return hit;
            }
        }
        return null;
    }

    public String readScreenSummary() {
        AccessibilityNodeInfo root = getBestAppRoot();
        if (root == null) {
            return "Unable to inspect the current screen.";
        }
        StringBuilder sb = new StringBuilder();
        collectReadableText(root, sb, 0, new int[]{0});
        String out = sb.toString().replaceAll("\\s+", " ").trim();
        if (out.isEmpty()) {
            return "No readable text found on the current screen.";
        }
        return out.length() > 420 ? out.substring(0, 420) + "..." : out;
    }

    private void collectReadableText(AccessibilityNodeInfo node, StringBuilder sb, int depth, int[] count) {
        if (node == null || depth > 14 || count[0] >= 28 || sb.length() > 500) {
            return;
        }
        if (node.isVisibleToUser()) {
            CharSequence t = node.getText();
            CharSequence d = node.getContentDescription();
            String val = (t != null && t.length() > 0) ? t.toString().trim()
                    : (d != null && d.length() > 0 ? d.toString().trim() : "");
            if (!val.isEmpty() && val.length() <= 120) {
                if (sb.length() > 0) {
                    sb.append(". ");
                }
                sb.append(val);
                count[0]++;
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            collectReadableText(node.getChild(i), sb, depth + 1, count);
        }
    }

    public String dumpUiTreeJson() {
        AccessibilityNodeInfo root = getBestAppRoot();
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
            if ((text != null && text.length() > 0) || (desc != null && desc.length() > 0) || node.isClickable() || node.isEditable()) {
                Rect r = new Rect();
                node.getBoundsInScreen(r);
                JSONObject obj = new JSONObject();
                obj.put("text", text != null ? text.toString() : "");
                obj.put("desc", desc != null ? desc.toString() : "");
                obj.put("clickable", node.isClickable());
                obj.put("editable", node.isEditable());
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
        String norm = action == null ? "" : action.trim().toLowerCase(Locale.ROOT);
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
            case "split_screen":
                return performGlobalAction(GLOBAL_ACTION_TOGGLE_SPLIT_SCREEN);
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
