package com.balajibiryani.core;

import android.app.Activity;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONObject;

/** Polls a scoped tracking endpoint with ETag/304 while a screen is foregrounded. */
public final class TripTracker {
    private static final long POLL_MS = 10000L;

    public interface Listener {
        void onUpdate(JSONObject payload);
        void onError(AppError error);
    }

    private final Activity activity;
    private String path;
    private final Listener listener;
    private final Handler handler = new Handler(Looper.getMainLooper());

    private String etag;
    private boolean running;
    private boolean inFlight;

    private final Runnable poll;

    public TripTracker(Activity activity, String path, Listener listener) {
        this.activity = activity;
        this.path = path;
        this.listener = listener;
        this.poll = this::runPoll;
    }

    private void runPoll() {
        if (!running) return;
        fetch();
        handler.postDelayed(poll, POLL_MS);
    }

    public void start() {
        if (running || path == null || path.isEmpty()) return;
        running = true;
        fetch();
        handler.postDelayed(poll, POLL_MS);
    }

    public void stop() {
        running = false;
        handler.removeCallbacks(poll);
    }

    /** Delivery offers can be matched to an assignment after the screen opens. */
    public void setPath(String path) {
        if (path == null) path = "";
        if (path.equals(this.path)) return;
        boolean wasRunning = running;
        stop();
        this.path = path;
        etag = null;
        latest = new JSONObject();
        if (wasRunning) start();
    }

    /** Last payload, kept so a render after rotation does not blank the map. */
    public JSONObject latest() { return latest; }

    public void refresh() { if (running) fetch(); }

    private JSONObject latest = new JSONObject();

    private void fetch() {
        if (!running || inFlight || path == null || path.isEmpty()) return;
        inFlight = true;
        Bg.run(() -> ApiClient.get(activity).getConditional(path, etag),
                result -> {
                    inFlight = false;
                    if (!running || result.notModified()) return;
                    etag = result.etag;
                    latest = Json.object(result.data);
                    listener.onUpdate(latest);
                },
                error -> {
                    inFlight = false;
                    if (running) listener.onError(error);
                });
    }
}
