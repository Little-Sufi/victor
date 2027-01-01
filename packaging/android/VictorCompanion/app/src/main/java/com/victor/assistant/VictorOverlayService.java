package com.victor.assistant;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.util.Locale;

/**
 * Top-middle animated Arc-Aurora wave & orb overlay for VICTOR Android.
 *
 * - Default position: TOP-MIDDLE directly under the status bar.
 * - Tap capsule: expands inline dropdown options (Voice, Full Orb, Dashboard, Lock/Unlock,
 *   Center, Auto-Manage, Hide) without leaving the active app.
 * - Drag capsule: repositions freely ONLY when unlocked; locked state pins the orb safely.
 * - Long-press capsule: toggles Orb Lock / Unlock with subtle tactile pulse.
 * - Never launches Google's native voice search popup.
 */
public class VictorOverlayService extends Service {
    public static final String KEY_ORB_LOCKED = "victor_orb_locked";
    public static final String KEY_OVERLAY_ENABLED = "victor_overlay_enabled";
    private static final String CHANNEL_ID = "victor_overlay";
    private static final String ALERT_CHANNEL_ID = "victor_alerts";
    private static final Object MIC_HANDOFF_LOCK = new Object();
    private static volatile long lastAlertNotifyMs = 0L;

    public static void notifyConnectionAlert(Context ctx, String title, String message) {
        if (ctx == null) {
            return;
        }
        long now = System.currentTimeMillis();
        if (now - lastAlertNotifyMs < 30000L && title != null && title.contains("Lost")) {
            return;
        }
        lastAlertNotifyMs = now;
        try {
            NotificationManager nm = ctx.getSystemService(NotificationManager.class);
            if (nm == null) {
                return;
            }
            NotificationChannel alertCh = new NotificationChannel(
                    ALERT_CHANNEL_ID, "VICTOR Alerts", NotificationManager.IMPORTANCE_HIGH);
            nm.createNotificationChannel(alertCh);
            Intent openIntent = new Intent(ctx, MainActivity.class)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
            PendingIntent pi = PendingIntent.getActivity(
                    ctx, 103, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
            Notification notif = new Notification.Builder(ctx, ALERT_CHANNEL_ID)
                    .setContentTitle(title == null ? "VICTOR Status" : title)
                    .setContentText(message == null ? "" : message)
                    .setStyle(new Notification.BigTextStyle().bigText(message == null ? "" : message))
                    .setSmallIcon(R.mipmap.ic_launcher)
                    .setContentIntent(pi)
                    .setAutoCancel(true)
                    .build();
            nm.notify(103, notif);
        } catch (Exception ignored) {
        }
    }

    private static volatile VictorOverlayService instance;
    private static volatile String liveStatus = "idle";
    private static volatile float liveAudioLevel = 0f;
    private static volatile boolean liveAutoManage = true;
    private static volatile boolean liveLocked = false;

    private WindowManager windowManager;
    private LinearLayout rootContainer;
    private TopWaveOrbView orbView;
    private LinearLayout dropdownMenu;
    private TextView lockChip;
    private TextView autoChip;
    private WindowManager.LayoutParams params;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private VictorLiveSession backgroundLiveSession;
    private TextView voiceChip;
    private boolean dropdownOpen = false;
    private float density = 1f;
    private int defaultTopY = 24;

    private final Runnable animTick = new Runnable() {
        @Override
        public void run() {
            if (orbView != null) {
                orbView.invalidate();
            }
            handler.postDelayed(this, 33L); // ~30 fps smooth wave animation
        }
    };

    public static boolean isRunning() {
        return instance != null;
    }

    public static boolean isBackgroundVoiceActive() {
        VictorOverlayService svc = instance;
        return svc != null && svc.backgroundLiveSession != null && svc.backgroundLiveSession.isActive();
    }

    public static boolean startBackgroundVoice(Context ctx) {
        VictorOverlayService svc = instance;
        if (svc == null) {
            return false;
        }
        return svc.startBackgroundVoiceInternal(false);
    }

    public static void stopBackgroundVoice() {
        VictorOverlayService svc = instance;
        if (svc != null) {
            svc.stopBackgroundVoiceInternal(false);
        }
    }

    private boolean hasRecordAudioPermission() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean startBackgroundVoiceInternal(boolean explicitUserTap) {
        if (!hasRecordAudioPermission()) {
            launchMain("auto_listen", null);
            return false;
        }
        synchronized (MIC_HANDOFF_LOCK) {
            SharedPreferences prefs = getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE);
            if (explicitUserTap) {
                prefs.edit().putBoolean(VictorAssistantCore.KEY_USER_STOPPED_VOICE, false).apply();
                VictorLiveSession.resetCooldowns();
            } else if (prefs.getBoolean(VictorAssistantCore.KEY_USER_STOPPED_VOICE, false)) {
                return false;
            }
            if (!VictorAssistantCore.isNetworkAvailable(this)) {
                liveStatus = "idle";
                handler.post(() -> {
                    refreshChips();
                    android.widget.Toast.makeText(
                            this,
                            "VICTOR offline — no internet connection. Local mode ready.",
                            android.widget.Toast.LENGTH_SHORT
                    ).show();
                });
                notifyConnectionAlert(this, "VICTOR Connection Lost",
                        "No internet detected. Open VICTOR for local offline voice & phone commands.");
                return false;
            }
            promoteForegroundWithMic();
            if (backgroundLiveSession == null) {
                backgroundLiveSession = new VictorLiveSession(this, new VictorLiveSession.Callback() {
                    @Override
                    public void onLiveState(String status, String subtitle) {
                        liveStatus = (status == null || status.isEmpty()) ? "listening" : status.toLowerCase(Locale.ROOT);
                        handler.post(VictorOverlayService.this::refreshChips);
                    }

                    @Override
                    public void onLiveInputLevel(float level) {
                        liveAudioLevel = Math.max(0f, Math.min(1f, level));
                    }

                    @Override
                    public void onLiveOutputLevel(float level) {
                        liveAudioLevel = Math.max(0f, Math.min(1f, level));
                    }

                    @Override
                    public void onLiveToolAction(String command, String result) {
                        liveStatus = "thinking";
                        handler.post(() -> android.widget.Toast.makeText(
                                VictorOverlayService.this,
                                "VICTOR: " + command,
                                android.widget.Toast.LENGTH_SHORT
                        ).show());
                    }

                    @Override
                    public void onLiveClosed(boolean fallbackRecommended, String reason) {
                        liveStatus = "idle";
                        liveAudioLevel = 0f;
                        handler.post(() -> {
                            refreshChips();
                            if (fallbackRecommended && reason != null && !reason.trim().isEmpty()) {
                                android.widget.Toast.makeText(
                                        VictorOverlayService.this,
                                        "VICTOR Live lost: " + reason,
                                        android.widget.Toast.LENGTH_SHORT
                                ).show();
                                notifyConnectionAlert(
                                        VictorOverlayService.this,
                                        "VICTOR Live Connection Lost",
                                        reason + " — tap to reopen or use local offline commands.");
                            }
                        });
                    }
                });
            }
            if (backgroundLiveSession.isActive()) {
                return true;
            }
            String persona = prefs.getString("active_character", "optimus_prime");
            VictorAudioDsp.VoicePreset preset = VictorAudioDsp.resolvePreset(persona);
            boolean started = backgroundLiveSession.start(preset, true);
            if (started) {
                liveStatus = "listening";
            } else {
                // No Gemini API key configured yet — open app so user can paste key.
                launchMain("auto_listen", null);
            }
            handler.post(this::refreshChips);
            return started;
        }
    }

    private void stopBackgroundVoiceInternal(boolean explicitUserTap) {
        synchronized (MIC_HANDOFF_LOCK) {
            if (explicitUserTap) {
                getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                        .edit().putBoolean(VictorAssistantCore.KEY_USER_STOPPED_VOICE, true).apply();
            }
            if (backgroundLiveSession != null) {
                backgroundLiveSession.stop("Overlay voice paused.");
            }
            liveStatus = "idle";
            liveAudioLevel = 0f;
            handler.post(this::refreshChips);
        }
    }

    private void toggleBackgroundVoiceInternal() {
        dropdownOpen = false;
        if (dropdownMenu != null) {
            dropdownMenu.setVisibility(View.GONE);
        }
        new Thread(() -> {
            if (backgroundLiveSession != null && backgroundLiveSession.isActive()) {
                stopBackgroundVoiceInternal(true);
            } else {
                startBackgroundVoiceInternal(true);
            }
        }, "victor-overlay-voice-toggle").start();
    }

    private void promoteForegroundWithMic() {
        NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "VICTOR Top Orb", NotificationManager.IMPORTANCE_LOW);
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(ch);
        }
        Intent openIntent = new Intent(this, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent pi = PendingIntent.getActivity(
                this, 0, openIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);

        Notification notif = new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("VICTOR Top Orb Active")
                .setContentText("Always-on voice ready · Tap wave for options · Long-press to lock")
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentIntent(pi)
                .build();
        if (Build.VERSION.SDK_INT >= 34) {
            int fgsType = ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE;
            if (hasRecordAudioPermission()) {
                fgsType |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
            }
            try {
                startForeground(102, notif, fgsType);
            } catch (Exception ignored) {
                startForeground(102, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            }
        } else {
            startForeground(102, notif);
        }
    }

    public static boolean isOrbLocked(Context ctx) {
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        return prefs.getBoolean(KEY_ORB_LOCKED, false);
    }

    public static void setOrbLocked(Context ctx, boolean locked) {
        liveLocked = locked;
        SharedPreferences prefs = ctx.getSharedPreferences(VictorAssistantCore.PREFS_NAME, Context.MODE_PRIVATE);
        prefs.edit().putBoolean(KEY_ORB_LOCKED, locked).apply();
        VictorOverlayService svc = instance;
        if (svc != null) {
            svc.handler.post(() -> {
                svc.refreshChips();
                if (svc.orbView != null) {
                    svc.orbView.invalidate();
                }
            });
        }
    }

    public static void pushState(String status, float audioLevel, boolean locked, boolean autoManage) {
        if (status != null && !status.isEmpty()) {
            liveStatus = status.toLowerCase(Locale.ROOT);
        }
        liveAudioLevel = Math.max(0f, Math.min(1f, audioLevel));
        liveLocked = locked;
        liveAutoManage = autoManage;
        VictorOverlayService svc = instance;
        if (svc != null) {
            svc.handler.post(svc::refreshChips);
        }
    }

    public static void pushAutoManage(boolean enabled) {
        liveAutoManage = enabled;
        VictorOverlayService svc = instance;
        if (svc != null) {
            svc.handler.post(svc::refreshChips);
        }
    }

    public static void centerOrb() {
        VictorOverlayService svc = instance;
        if (svc != null) {
            svc.handler.post(svc::resetToTopMiddle);
        }
    }

    @Override
    public void onCreate() {
        super.onCreate();
        instance = this;
        density = getResources().getDisplayMetrics().density;
        liveLocked = isOrbLocked(this);
        liveAutoManage = VictorMobileAutopilot.isEnabled(this);
        getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                .edit().putBoolean(KEY_OVERLAY_ENABLED, true).apply();

        int sbRes = getResources().getIdentifier("status_bar_height", "dimen", "android");
        int sbPx = sbRes > 0 ? getResources().getDimensionPixelSize(sbRes) : Math.round(24 * density);
        defaultTopY = sbPx + Math.round(6 * density);

        promoteForegroundWithMic();

        windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
        buildOverlayViews();

        params = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.CENTER_HORIZONTAL;
        params.x = 0;
        params.y = defaultTopY;

        windowManager.addView(rootContainer, params);
        handler.post(animTick);
    }

    private void buildOverlayViews() {
        rootContainer = new LinearLayout(this);
        rootContainer.setOrientation(LinearLayout.VERTICAL);
        rootContainer.setGravity(Gravity.CENTER_HORIZONTAL);

        orbView = new TopWaveOrbView(this);
        LinearLayout.LayoutParams orbLp = new LinearLayout.LayoutParams(
                Math.round(122 * density), Math.round(34 * density));
        orbView.setLayoutParams(orbLp);
        orbView.setOnTouchListener(new OrbTouchListener());
        rootContainer.addView(orbView);

        // Inline dropdown menu shown directly under the top-middle orb on tap.
        dropdownMenu = new LinearLayout(this);
        dropdownMenu.setOrientation(LinearLayout.VERTICAL);
        dropdownMenu.setGravity(Gravity.CENTER_HORIZONTAL);
        int pad = Math.round(8 * density);
        dropdownMenu.setPadding(pad, pad, pad, pad);
        GradientDrawable cardBg = new GradientDrawable();
        cardBg.setShape(GradientDrawable.RECTANGLE);
        cardBg.setCornerRadius(16 * density);
        cardBg.setColor(Color.parseColor("#E808131F"));
        cardBg.setStroke(Math.round(1.2f * density), Color.parseColor("#6638BDF8"));
        dropdownMenu.setBackground(cardBg);

        LinearLayout row1 = new LinearLayout(this);
        row1.setOrientation(LinearLayout.HORIZONTAL);
        row1.setGravity(Gravity.CENTER);
        voiceChip = makeChip(isBackgroundVoiceActive() ? "VOICE ON" : "VOICE", "#059669", v -> toggleBackgroundVoiceInternal());
        row1.addView(voiceChip);
        row1.addView(makeChip("FULL ORB", "#0284C7", v -> launchMain("window_mode", "orb_window")));
        row1.addView(makeChip("DASH", "#1E3A5F", v -> launchMain("window_mode", "expanded_pill")));
        dropdownMenu.addView(row1);

        LinearLayout row2 = new LinearLayout(this);
        row2.setOrientation(LinearLayout.HORIZONTAL);
        row2.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams r2Lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        r2Lp.topMargin = Math.round(6 * density);
        row2.setLayoutParams(r2Lp);

        lockChip = makeChip(liveLocked ? "UNLOCK" : "LOCK", liveLocked ? "#D97706" : "#334155", v -> {
            setOrbLocked(this, !liveLocked);
            pulseVibrate();
        });
        row2.addView(lockChip);

        row2.addView(makeChip("CENTER", "#334155", v -> resetToTopMiddle()));

        autoChip = makeChip(liveAutoManage ? "AUTO ON" : "AUTO OFF", liveAutoManage ? "#0E7490" : "#475569", v -> {
            VictorMobileAutopilot.setEnabled(this, !VictorMobileAutopilot.isEnabled(this));
            refreshChips();
        });
        row2.addView(autoChip);

        row2.addView(makeChip("HIDE", "#991B1B", v -> {
            getSharedPreferences(VictorAssistantCore.PREFS_NAME, MODE_PRIVATE)
                    .edit().putBoolean(KEY_OVERLAY_ENABLED, false).apply();
            stopSelf();
        }));
        dropdownMenu.addView(row2);

        LinearLayout.LayoutParams ddLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        ddLp.topMargin = Math.round(6 * density);
        dropdownMenu.setLayoutParams(ddLp);
        dropdownMenu.setVisibility(View.GONE);
        rootContainer.addView(dropdownMenu);
    }

    private TextView makeChip(String label, String hexBg, View.OnClickListener onClick) {
        TextView tv = new TextView(this);
        tv.setText(label);
        tv.setTextColor(Color.WHITE);
        tv.setTextSize(10.5f);
        tv.setTypeface(Typeface.DEFAULT_BOLD);
        tv.setGravity(Gravity.CENTER);
        int ph = Math.round(9 * density);
        int pv = Math.round(6 * density);
        tv.setPadding(ph, pv, ph, pv);

        GradientDrawable bg = new GradientDrawable();
        bg.setShape(GradientDrawable.RECTANGLE);
        bg.setCornerRadius(10 * density);
        bg.setColor(Color.parseColor(hexBg));
        tv.setBackground(bg);

        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        lp.setMarginStart(Math.round(3 * density));
        lp.setMarginEnd(Math.round(3 * density));
        tv.setLayoutParams(lp);
        tv.setOnClickListener(onClick);
        return tv;
    }

    private void refreshChips() {
        if (voiceChip != null) {
            boolean voiceOn = isBackgroundVoiceActive();
            voiceChip.setText(voiceOn ? "VOICE ON" : "VOICE");
            GradientDrawable bg = (GradientDrawable) voiceChip.getBackground();
            bg.setColor(Color.parseColor(voiceOn ? "#10B981" : "#059669"));
        }
        if (lockChip != null) {
            lockChip.setText(liveLocked ? "UNLOCK" : "LOCK");
            GradientDrawable bg = (GradientDrawable) lockChip.getBackground();
            bg.setColor(Color.parseColor(liveLocked ? "#D97706" : "#334155"));
        }
        if (autoChip != null) {
            autoChip.setText(liveAutoManage ? "AUTO ON" : "AUTO OFF");
            GradientDrawable bg = (GradientDrawable) autoChip.getBackground();
            bg.setColor(Color.parseColor(liveAutoManage ? "#0E7490" : "#475569"));
        }
    }

    private void toggleDropdown() {
        dropdownOpen = !dropdownOpen;
        if (dropdownMenu != null) {
            dropdownMenu.setVisibility(dropdownOpen ? View.VISIBLE : View.GONE);
        }
    }

    private void resetToTopMiddle() {
        if (params != null && windowManager != null && rootContainer != null) {
            params.x = 0;
            params.y = defaultTopY;
            try {
                windowManager.updateViewLayout(rootContainer, params);
            } catch (Exception ignored) {
            }
        }
    }

    private void launchMain(String extraKey, String extraVal) {
        dropdownOpen = false;
        if (dropdownMenu != null) {
            dropdownMenu.setVisibility(View.GONE);
        }
        Intent launch = new Intent(this, MainActivity.class);
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        if ("auto_listen".equals(extraKey)) {
            launch.putExtra("auto_listen", true);
        } else if (extraKey != null && extraVal != null) {
            launch.putExtra(extraKey, extraVal);
        }
        startActivity(launch);
    }

    private void pulseVibrate() {
        try {
            Vibrator v = (Vibrator) getSystemService(Context.VIBRATOR_SERVICE);
            if (v != null && v.hasVibrator()) {
                v.vibrate(VibrationEffect.createOneShot(28, VibrationEffect.DEFAULT_AMPLITUDE));
            }
        } catch (Exception ignored) {
        }
    }

    private final class OrbTouchListener implements View.OnTouchListener {
        int initX, initY;
        float touchX, touchY;
        boolean moved;
        boolean longPressTriggered;
        long downTime;

        private final Runnable longPressRunnable = () -> {
            if (!moved) {
                longPressTriggered = true;
                setOrbLocked(VictorOverlayService.this, !liveLocked);
                pulseVibrate();
            }
        };

        @Override
        public boolean onTouch(View v, MotionEvent event) {
            switch (event.getAction()) {
                case MotionEvent.ACTION_DOWN:
                    initX = params.x;
                    initY = params.y;
                    touchX = event.getRawX();
                    touchY = event.getRawY();
                    downTime = System.currentTimeMillis();
                    moved = false;
                    longPressTriggered = false;
                    handler.postDelayed(longPressRunnable, 650L);
                    return true;
                case MotionEvent.ACTION_MOVE:
                    float dx = event.getRawX() - touchX;
                    float dy = event.getRawY() - touchY;
                    if (Math.hypot(dx, dy) > 10 * density) {
                        handler.removeCallbacks(longPressRunnable);
                        moved = true;
                        if (!liveLocked) {
                            params.x = initX + Math.round(dx);
                            params.y = Math.max(Math.round(4 * density), initY + Math.round(dy));
                            try {
                                windowManager.updateViewLayout(rootContainer, params);
                            } catch (Exception ignored) {
                            }
                        }
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                    handler.removeCallbacks(longPressRunnable);
                    if (longPressTriggered) {
                        return true;
                    }
                    if (!moved && (System.currentTimeMillis() - downTime) < 650L) {
                        toggleDropdown();
                    }
                    return true;
                case MotionEvent.ACTION_CANCEL:
                    handler.removeCallbacks(longPressRunnable);
                    return true;
                default:
                    return false;
            }
        }
    }

    /**
     * Custom animated Arc-Aurora orb + dynamic audio wave pill view.
     */
    private final class TopWaveOrbView extends View {
        private final Paint bgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint borderPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint orbPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint arcPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint wavePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint lockPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF pillRect = new RectF();
        private final RectF arcRect = new RectF();
        private float phase = 0f;

        TopWaveOrbView(Context context) {
            super(context);
            bgPaint.setColor(Color.parseColor("#E6060F1A"));
            borderPaint.setStyle(Paint.Style.STROKE);
            borderPaint.setStrokeWidth(1.4f * density);
            arcPaint.setStyle(Paint.Style.STROKE);
            arcPaint.setStrokeCap(Paint.Cap.ROUND);
            arcPaint.setStrokeWidth(2.0f * density);
            wavePaint.setStrokeCap(Paint.Cap.ROUND);
            wavePaint.setStrokeWidth(2.6f * density);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            float w = getWidth();
            float h = getHeight();
            if (w <= 0 || h <= 0) {
                return;
            }
            phase += "speaking".equals(liveStatus) ? 0.24f : ("listening".equals(liveStatus) ? 0.18f : ("thinking".equals(liveStatus) ? 0.20f : 0.08f));

            int primaryColor = colorForState(liveStatus);
            pillRect.set(1.5f * density, 1.5f * density, w - 1.5f * density, h - 1.5f * density);
            canvas.drawRoundRect(pillRect, h / 2f, h / 2f, bgPaint);

            borderPaint.setColor(liveLocked ? Color.parseColor("#D9F59E0B") : withAlpha(primaryColor, 175));
            canvas.drawRoundRect(pillRect, h / 2f, h / 2f, borderPaint);

            // Mini glowing Arc-Aurora orb on left side.
            float orbCx = h * 0.52f;
            float orbCy = h * 0.50f;
            float orbR = h * 0.28f;
            orbPaint.setShader(new LinearGradient(
                    orbCx - orbR, orbCy - orbR, orbCx + orbR, orbCy + orbR,
                    primaryColor, Color.parseColor("#A5F3FC"), Shader.TileMode.CLAMP));
            float pulseR = orbR * (0.90f + 0.12f * (float) Math.sin(phase) + liveAudioLevel * 0.22f);
            canvas.drawCircle(orbCx, orbCy, pulseR, orbPaint);

            arcPaint.setColor(withAlpha(Color.WHITE, 210));
            arcRect.set(orbCx - orbR * 1.18f, orbCy - orbR * 1.18f, orbCx + orbR * 1.18f, orbCy + orbR * 1.18f);
            float sweepStart = (float) Math.toDegrees(phase * 1.3f) % 360f;
            canvas.drawArc(arcRect, sweepStart, 115f, false, arcPaint);
            canvas.drawArc(arcRect, sweepStart + 180f, 80f, false, arcPaint);

            // 5 dynamic audio wave bars in center.
            wavePaint.setColor(primaryColor);
            float barsStart = h * 1.15f;
            float spacing = 9.5f * density;
            float baseAmp = ("speaking".equals(liveStatus) || "listening".equals(liveStatus))
                    ? Math.max(0.32f, liveAudioLevel)
                    : ("thinking".equals(liveStatus) ? 0.28f : 0.12f);
            for (int i = 0; i < 5; i++) {
                float x = barsStart + i * spacing;
                float sine = (float) (0.5 + 0.5 * Math.sin(phase * 1.8f + i * 0.9f));
                float barH = (4f * density) + sine * baseAmp * (h * 0.56f);
                canvas.drawLine(x, orbCy - barH / 2f, x, orbCy + barH / 2f, wavePaint);
            }

            // Right-side status dot: gold when orb position is LOCKED, emerald when Auto-Manage is active.
            float dotX = w - 12f * density;
            if (liveLocked) {
                lockPaint.setColor(Color.parseColor("#F59E0B"));
                canvas.drawCircle(dotX, orbCy, 3.8f * density, lockPaint);
            } else if (liveAutoManage) {
                lockPaint.setColor(Color.parseColor("#10B981"));
                canvas.drawCircle(dotX, orbCy, 3.0f * density, lockPaint);
            } else {
                lockPaint.setColor(Color.parseColor("#64748B"));
                canvas.drawCircle(dotX, orbCy, 2.5f * density, lockPaint);
            }
        }

        private int colorForState(String st) {
            if ("listening".equals(st)) return Color.parseColor("#10B981");
            if ("thinking".equals(st)) return Color.parseColor("#F59E0B");
            if ("speaking".equals(st)) return Color.parseColor("#38BDF8");
            return Color.parseColor("#0EA5E9");
        }

        private int withAlpha(int color, int alpha) {
            return Color.argb(alpha, Color.red(color), Color.green(color), Color.blue(color));
        }
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        stopBackgroundVoiceInternal(false);
        handler.removeCallbacks(animTick);
        if (windowManager != null && rootContainer != null) {
            try {
                windowManager.removeView(rootContainer);
            } catch (Exception ignored) {
            }
        }
        if (instance == this) {
            instance = null;
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
