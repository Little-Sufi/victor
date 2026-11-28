package com.victor.assistant;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.IBinder;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.TextView;

/**
 * Tiny non-intrusive edge-docked Floating Neural Orb overlay.
 * Passes touch/keyboard focus cleanly through FLAG_NOT_FOCUSABLE + FLAG_NOT_TOUCH_MODAL
 * so Android soft keyboards and underlying apps operate with zero interference.
 */
public class VictorOverlayService extends Service {
    private static final String CHANNEL_ID = "victor_overlay";
    private WindowManager windowManager;
    private View orbView;
    private long lastTapTime = 0L;

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "VICTOR Mini Orb", NotificationManager.IMPORTANCE_LOW);
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(ch);
        }
        Notification notif = new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("VICTOR Mini Orb Active")
                .setContentText("Tap for voice command · Double-tap for full HUD · Hold to hide")
                .setSmallIcon(R.mipmap.ic_launcher)
                .build();
        startForeground(102, notif);

        windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
        TextView orb = new TextView(this);
        orb.setText("V");
        orb.setTypeface(Typeface.DEFAULT_BOLD);
        orb.setTextColor(Color.parseColor("#00F0FF"));
        orb.setTextSize(15f);
        orb.setGravity(Gravity.CENTER);
        orb.setAlpha(0.84f);

        GradientDrawable circle = new GradientDrawable();
        circle.setShape(GradientDrawable.OVAL);
        circle.setColor(Color.parseColor("#D804121B"));
        circle.setStroke(Math.round(2.5f * getResources().getDisplayMetrics().density), Color.parseColor("#00E5FF"));
        orb.setBackground(circle);

        float density = getResources().getDisplayMetrics().density;
        int sizePx = Math.round(40 * density);
        int screenW = getResources().getDisplayMetrics().widthPixels;

        WindowManager.LayoutParams params = new WindowManager.LayoutParams(
                sizePx,
                sizePx,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.START;
        params.x = Math.max(8, screenW - sizePx - Math.round(10 * density));
        params.y = Math.round(240 * density);

        orb.setOnTouchListener(new View.OnTouchListener() {
            int initX, initY;
            float touchX, touchY;
            boolean moved;
            long downTime;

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
                        orb.setAlpha(1.0f);
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx = event.getRawX() - touchX;
                        float dy = event.getRawY() - touchY;
                        if (Math.hypot(dx, dy) > 10) {
                            moved = true;
                            params.x = initX + Math.round(dx);
                            params.y = initY + Math.round(dy);
                            windowManager.updateViewLayout(orb, params);
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        orb.setAlpha(0.84f);
                        if (moved) {
                            // Snap gently to nearest left/right screen edge so center screen stays clear
                            int curScreenW = getResources().getDisplayMetrics().widthPixels;
                            params.x = (params.x + sizePx / 2 < curScreenW / 2)
                                    ? Math.round(8 * density)
                                    : Math.max(8, curScreenW - sizePx - Math.round(8 * density));
                            windowManager.updateViewLayout(orb, params);
                            return true;
                        }
                        long now = System.currentTimeMillis();
                        if (now - downTime > 650) {
                            stopSelf();
                            return true;
                        }
                        boolean isDoubleTap = (now - lastTapTime) < 360;
                        lastTapTime = now;
                        Intent launch = new Intent(VictorOverlayService.this, MainActivity.class);
                        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                        launch.putExtra("auto_listen", !isDoubleTap);
                        startActivity(launch);
                        return true;
                }
                return false;
            }
        });

        orbView = orb;
        windowManager.addView(orbView, params);
    }

    @Override
    public void onDestroy() {
        if (windowManager != null && orbView != null) {
            try {
                windowManager.removeView(orbView);
            } catch (Exception ignored) {
            }
        }
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
