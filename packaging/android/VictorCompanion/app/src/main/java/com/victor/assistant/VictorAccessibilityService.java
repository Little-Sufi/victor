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

    @Override
    public void onDestroy() {
        instance = null;
        super.onDestroy();
    }

    public static boolean isEnabledInSettings(android.content.Context ctx) {
        if (ctx == null) {
            return false;
        }
        try {
            String enabled = android.provider.Settings.Secure.getString(
                    ctx.getContentResolver(),
                    android.provider.Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES);
            if (enabled == null || enabled.isEmpty()) {
                return false;
            }
            String expected = ctx.getPackageName() + "/" + VictorAccessibilityService.class.getName();
            String shortName = ctx.getPackageName() + "/.VictorAccessibilityService";
            return enabled.contains(expected) || enabled.contains(shortName);
        } catch (Exception ignored) {
            return false;
        }
    }

    public boolean tapAt(float x, float y) {
        Path path = new Path();
        path.moveTo(x, y);
        GestureDescription.StrokeDescription stroke = new GestureDescription.StrokeDescription(path, 0, 90);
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
        AccessibilityNodeInfo best = null;
        boolean bestFocused = false;
        int bestScore = -1;
        try {
            List<android.view.accessibility.AccessibilityWindowInfo> windows = getWindows();
            if (windows != null) {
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
                    boolean focused = w.isFocused() || w.isActive();
                    int score = estimateTreeWeight(root, 0, 40);
                    if ((focused && !bestFocused)
                            || (focused == bestFocused && score > bestScore)) {
                        best = root;
                        bestFocused = focused;
                        bestScore = score;
                    }
                }
            }
        } catch (Exception ignored) {
        }
        if (best != null && bestScore > 0) {
            return best;
        }
        AccessibilityNodeInfo active = getRootInActiveWindow();
        if (active != null && active.getPackageName() != null
                && !isIgnoredPackage(active.getPackageName().toString())) {
            return active;
        }
        return best != null ? best : active;
    }

    private int estimateTreeWeight(AccessibilityNodeInfo node, int depth, int cap) {
        if (node == null || depth > 8 || cap <= 0) {
            return 0;
        }
        int count = 1;
        int children = node.getChildCount();
        for (int i = 0; i < children && count < cap; i++) {
            count += estimateTreeWeight(node.getChild(i), depth + 1, cap - count);
        }
        return count;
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
                || low.contains("gboard")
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
        // Fallback: match text, contentDescription, hintText, or viewIdResourceName case-insensitively.
        AccessibilityNodeInfo matched = findNodeFuzzy(root, needle.toLowerCase(Locale.ROOT), 0);
        return matched != null && invokeNodeOrParent(matched, action, longClick);
    }

    private boolean invokeNodeOrParent(AccessibilityNodeInfo node, int action, boolean longClick) {
        AccessibilityNodeInfo cur = node;
        while (cur != null) {
            if ((longClick && cur.isLongClickable()) || (!longClick && cur.isClickable())) {
                if (cur.performAction(action)) {
                    return true;
                }
                break;
            }
            cur = cur.getParent();
        }
        // Gesture fallback at node center when performAction returns false or node isn't flagged clickable.
        Rect r = new Rect();
        node.getBoundsInScreen(r);
        if (r.width() > 0 && r.height() > 0) {
            return longClick ? longPressAt(r.centerX(), r.centerY()) : tapAt(r.centerX(), r.centerY());
        }
        return false;
    }

    private boolean nodeMatchesNeedle(AccessibilityNodeInfo node, String needleLower) {
        CharSequence t = node.getText();
        if (t != null && t.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
            return true;
        }
        CharSequence d = node.getContentDescription();
        if (d != null && d.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
            return true;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            CharSequence h = node.getHintText();
            if (h != null && h.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
                return true;
            }
        }
        String vid = node.getViewIdResourceName();
        return vid != null && vid.toLowerCase(Locale.ROOT).contains(needleLower);
    }

    private AccessibilityNodeInfo findNodeFuzzy(AccessibilityNodeInfo node, String needleLower, int depth) {
        if (node == null || depth > 24) {
            return null;
        }
        if (node.isVisibleToUser() && nodeMatchesNeedle(node, needleLower)) {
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

    public boolean tapSearchBox() {
        AccessibilityNodeInfo root = getBestAppRoot();
        if (root == null) {
            return false;
        }
        String[] searchHints = new String[]{
                "ask meta ai or search",
                "search…",
                "search...",
                "search",
                "search_bar",
                "search_input",
                "search_src_text",
                "menuitem_search",
                "search_icon",
                "find"
        };
        for (String hint : searchHints) {
            AccessibilityNodeInfo hit = findNodeFuzzy(root, hint, 0);
            if (hit != null && invokeNodeOrParent(hit, AccessibilityNodeInfo.ACTION_CLICK, false)) {
                return true;
            }
        }
        return false;
    }

    public boolean openChatByName(String chatName) {
        if (chatName == null || chatName.trim().isEmpty()) {
            return false;
        }
        String target = chatName.trim();
        // Fast path: if chat is already visible on screen, tap it immediately.
        if (clickNodeByText(target)) {
            return true;
        }
        // Otherwise tap the app's search box, wait briefly, type the contact/chat name, and tap result.
        if (tapSearchBox()) {
            sleepQuietly(320L);
        }
        boolean typed = false;
        for (int i = 0; i < 6; i++) {
            if (typeText(target)) {
                typed = true;
                break;
            }
            sleepQuietly(180L);
        }
        if (!typed) {
            return false;
        }
        for (int i = 0; i < 6; i++) {
            sleepQuietly(220L);
            AccessibilityNodeInfo root = getBestAppRoot();
            if (root == null) {
                continue;
            }
            AccessibilityNodeInfo hit = findChatResultNode(root, target.toLowerCase(Locale.ROOT), 0);
            if (hit != null && invokeNodeOrParent(hit, AccessibilityNodeInfo.ACTION_CLICK, false)) {
                return true;
            }
        }
        return false;
    }

    private AccessibilityNodeInfo findChatResultNode(AccessibilityNodeInfo node, String needleLower, int depth) {
        if (node == null || depth > 24) {
            return null;
        }
        if (node.isVisibleToUser() && !isEditableNode(node)) {
            CharSequence t = node.getText();
            if (t != null && t.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
                return node;
            }
            CharSequence d = node.getContentDescription();
            if (d != null && d.toString().toLowerCase(Locale.ROOT).contains(needleLower)) {
                return node;
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo hit = findChatResultNode(node.getChild(i), needleLower, depth + 1);
            if (hit != null) {
                return hit;
            }
        }
        return null;
    }

    private boolean isEditableNode(AccessibilityNodeInfo node) {
        if (node == null) {
            return false;
        }
        if (node.isEditable()) {
            return true;
        }
        CharSequence cls = node.getClassName();
        return cls != null && cls.toString().toLowerCase(Locale.ROOT).contains("edittext");
    }

    private void sleepQuietly(long ms) {
        try {
            Thread.sleep(ms);
        } catch (InterruptedException ignored) {
        }
    }

    public boolean typeText(String text) {
        AccessibilityNodeInfo root = getBestAppRoot();
        if (root == null || text == null) {
            return false;
        }
        AccessibilityNodeInfo target = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (target == null || !isEditableNode(target)) {
            target = root.findFocus(AccessibilityNodeInfo.FOCUS_ACCESSIBILITY);
        }
        if (target == null || !isEditableNode(target)) {
            target = findBottomEditable(root);
        }
        if (target == null) {
            target = findFirstEditable(root, 0);
        }
        if (target == null) {
            // Try common WhatsApp/chat box IDs or hints before giving up.
            target = findNodeFuzzy(root, "entry", 0);
            if (target == null) target = findNodeFuzzy(root, "message", 0);
            if (target == null) target = findNodeFuzzy(root, "search_src_text", 0);
            if (target != null && !isEditableNode(target)) {
                invokeNodeOrParent(target, AccessibilityNodeInfo.ACTION_CLICK, false);
                sleepQuietly(180L);
                AccessibilityNodeInfo refreshed = getBestAppRoot();
                target = refreshed != null ? findFirstEditable(refreshed, 0) : null;
            }
        }
        if (target == null) {
            return false;
        }
        Bundle args = new Bundle();
        args.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text);
        target.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
        if (target.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
            return true;
        }
        // Retry after tapping the field center so apps like WhatsApp focus the EditText first.
        Rect r = new Rect();
        target.getBoundsInScreen(r);
        if (r.width() > 0 && r.height() > 0) {
            tapAt(r.centerX(), r.centerY());
            sleepQuietly(140L);
        } else {
            target.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            sleepQuietly(120L);
        }
        AccessibilityNodeInfo refreshed = getBestAppRoot();
        AccessibilityNodeInfo retry = refreshed != null ? refreshed.findFocus(AccessibilityNodeInfo.FOCUS_INPUT) : target;
        if (retry == null || !isEditableNode(retry)) {
            retry = refreshed != null ? findFirstEditable(refreshed, 0) : target;
        }
        if (retry != null && retry.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) {
            return true;
        }
        // Final fallback: clipboard + ACTION_PASTE.
        try {
            android.content.ClipboardManager cb = (android.content.ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            if (cb != null && retry != null) {
                cb.setPrimaryClip(android.content.ClipData.newPlainText("VICTOR", text));
                return retry.performAction(AccessibilityNodeInfo.ACTION_PASTE);
            }
        } catch (Exception ignored) {
        }
        return false;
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
            if (target.performAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.getId())) {
                return true;
            }
        }
        return target.performAction(AccessibilityNodeInfo.ACTION_CLICK);
    }

    private AccessibilityNodeInfo findFirstEditable(AccessibilityNodeInfo node, int depth) {
        if (node == null || depth > 24) {
            return null;
        }
        if (isEditableNode(node) && node.isVisibleToUser()) {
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

    private AccessibilityNodeInfo findBottomEditable(AccessibilityNodeInfo root) {
        AccessibilityNodeInfo[] best = new AccessibilityNodeInfo[1];
        int[] bestBottom = new int[]{-1};
        scanBottomEditable(root, 0, best, bestBottom);
        return best[0];
    }

    private void scanBottomEditable(AccessibilityNodeInfo node, int depth, AccessibilityNodeInfo[] best, int[] bestBottom) {
        if (node == null || depth > 24) {
            return;
        }
        if (isEditableNode(node) && node.isVisibleToUser()) {
            Rect r = new Rect();
            node.getBoundsInScreen(r);
            if (r.height() > 0 && r.bottom >= bestBottom[0]) {
                bestBottom[0] = r.bottom;
                best[0] = node;
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            scanBottomEditable(node.getChild(i), depth + 1, best, bestBottom);
        }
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
        return out.length() > 1100 ? out.substring(0, 1100) + "..." : out;
    }

    private void collectReadableText(AccessibilityNodeInfo node, StringBuilder sb, int depth, int[] count) {
        if (node == null || depth > 24 || count[0] >= 60 || sb.length() > 1200) {
            return;
        }
        if (node.isVisibleToUser()) {
            CharSequence t = node.getText();
            CharSequence d = node.getContentDescription();
            CharSequence h = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ? node.getHintText() : null;
            String val = (t != null && t.length() > 0) ? t.toString().trim()
                    : (d != null && d.length() > 0 ? d.toString().trim()
                    : (h != null && h.length() > 0 ? h.toString().trim() : ""));
            if (!val.isEmpty() && val.length() <= 140) {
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
        if (node == null || out.length() >= 140 || depth > 24) {
            return;
        }
        try {
            CharSequence text = node.getText();
            CharSequence desc = node.getContentDescription();
            CharSequence hint = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ? node.getHintText() : null;
            String viewId = node.getViewIdResourceName();
            boolean hasLabel = (text != null && text.length() > 0)
                    || (desc != null && desc.length() > 0)
                    || (hint != null && hint.length() > 0);
            if (hasLabel || node.isClickable() || isEditableNode(node)) {
                Rect r = new Rect();
                node.getBoundsInScreen(r);
                JSONObject obj = new JSONObject();
                obj.put("text", text != null ? text.toString() : "");
                obj.put("desc", desc != null ? desc.toString() : "");
                if (hint != null && hint.length() > 0) {
                    obj.put("hint", hint.toString());
                }
                if (viewId != null && !viewId.isEmpty()) {
                    obj.put("id", viewId);
                }
                obj.put("clickable", node.isClickable());
                obj.put("editable", isEditableNode(node));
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
