package com.victor.assistant;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.IBinder;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.TextView;

/**
 * Floating draggable Neural Orb bubble overlay for one-tap access anywhere on Android.
 */
public class VictorOverlayService extends Service {
    private static final String CHANNEL_ID = "victor_overlay";
    private WindowManager windowManager;
    private View orbView;

    @Override
    public void onCreate() {
        super.onCreate();
        NotificationChannel ch = new NotificationChannel(CHANNEL_ID, "VICTOR Floating Orb", NotificationManager.IMPORTANCE_LOW);
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (nm != null) {
            nm.createNotificationChannel(ch);
        }
        Notification notif = new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("VICTOR Floating Orb")
                .setContentText("Tap orb to open VICTOR AI or hold to minimize")
                .setSmallIcon(R.mipmap.ic_launcher)
                .build();
        startForeground(102, notif);

        windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
        TextView orb = new TextView(this);
        orb.setText("V");
        orb.setTextColor(Color.parseColor("#00F0FF"));
        orb.setTextSize(20f);
        orb.setGravity(Gravity.CENTER);

        GradientDrawable circle = new GradientDrawable();
        circle.setShape(GradientDrawable.OVAL);
        circle.setColor(Color.parseColor("#E607151F"));
        circle.setStroke(5, Color.parseColor("#00F0FF"));
        orb.setBackground(circle);

        int sizePx = Math.round(58 * getResources().getDisplayMetrics().density);
        WindowManager.LayoutParams params = new WindowManager.LayoutParams(
                sizePx, sizePx,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,
                PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.START;
        params.x = 40;
        params.y = 260;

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
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx = event.getRawX() - touchX;
                        float dy = event.getRawY() - touchY;
                        if (Math.hypot(dx, dy) > 12) {
                            moved = true;
                            params.x = initX + Math.round(dx);
                            params.y = initY + Math.round(dy);
                            windowManager.updateViewLayout(orb, params);
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                        if (!moved) {
                            if (System.currentTimeMillis() - downTime > 700) {
                                stopSelf();
                            } else {
                                Intent launch = new Intent(VictorOverlayService.this, MainActivity.class);
                                launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                                launch.putExtra("auto_listen", true);
                                startActivity(launch);
                            }
                        }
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
