package com.balajibiryani.core;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.Collections;
import java.util.HashSet;
import java.util.Set;

/**
 * Polls /notifications only while an activity is resumed. No services and no background tracking.
 * On Android 13+ the system notification may be suppressed if the user has not granted
 * notification permission; an in-app toast is used as a fallback.
 */
public final class NotificationPoll {
    private static final long INTERVAL_MS = 45000L;
    private static final String CHANNEL = "balajibiryani_updates";
    private static NotificationPoll instance;

    private final Context context;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Set<String> shown = Collections.synchronizedSet(new HashSet<>());
    private boolean running;

    private NotificationPoll(Context context) { this.context = context.getApplicationContext(); }

    public static synchronized NotificationPoll get(Context context) {
        if (instance == null) instance = new NotificationPoll(context);
        return instance;
    }

    public void start() {
        if (running) return;
        running = true;
        handler.removeCallbacks(loop);
        handler.postDelayed(loop, 2500L);
    }

    public void stop() {
        running = false;
        handler.removeCallbacks(loop);
    }

    private final Runnable loop = new Runnable() {
        @Override public void run() {
            if (!running) return;
            Bg.run(() -> ApiClient.get(context).get(ApiClient.query("/notifications", "unread_only", "1",
                            "limit", "10")),
                    data -> {
                        for (JSONObject n : Json.objects(data)) {
                            String id = Json.str(n, "id", "public_id");
                            if (id.isEmpty() || !shown.add(id)) continue;
                            show(n);
                        }
                    },
                    error -> { /* polling is best effort */ });
            if (running) handler.postDelayed(this, INTERVAL_MS);
        }
    };

    private void show(JSONObject n) {
        String title = Json.str(n, "title", "Balaji Biryani update");
        String body = Json.str(n, "body", "message");
        NotificationManager manager = (NotificationManager) context.getSystemService(Context.NOTIFICATION_SERVICE);
        if (manager != null && !manager.areNotificationsEnabled()) {
            Toast.makeText(context, title + ": " + body, Toast.LENGTH_SHORT).show();
            return;
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                NotificationChannel channel = new NotificationChannel(CHANNEL, "Balaji Biryani updates",
                        NotificationManager.IMPORTANCE_DEFAULT);
                manager.createNotificationChannel(channel);
            }
            Notification.Builder builder = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                    ? new Notification.Builder(context, CHANNEL)
                    : new Notification.Builder(context);
            builder.setSmallIcon(android.R.drawable.stat_notify_chat)
                    .setContentTitle(title)
                    .setContentText(body)
                    .setAutoCancel(true);
            manager.notify((int) (System.currentTimeMillis() % 100000), builder.build());
        } catch (Exception e) {
            Toast.makeText(context, title + ": " + body, Toast.LENGTH_SHORT).show();
        }
    }
}
