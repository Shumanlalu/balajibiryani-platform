package com.balajibiryani.core;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationListener;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * Foreground-only device location using Android's platform LocationManager.
 * No Google Play Services, no background service. Approximate (coarse-only)
 * permission is accepted and reported honestly to the backend.
 */
public final class DeviceLocation {
    private static final long FIX_TIMEOUT_MS = 15000L;

    public static final class Fix {
        public final double latitude;
        public final double longitude;
        public final float accuracy;
        public final String source;
        public final String recordedAt;
        public final boolean approximate;

        Fix(double latitude, double longitude, float accuracy, String source, boolean approximate) {
            this.latitude = latitude;
            this.longitude = longitude;
            this.accuracy = accuracy;
            this.source = source;
            this.approximate = approximate;
            SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
            format.setTimeZone(TimeZone.getTimeZone("UTC"));
            this.recordedAt = format.format(new Date());
        }
    }

    public interface Callback {
        void onLocation(Fix fix);
        void onUnavailable(String reason);
    }

    private DeviceLocation() {}

    public static boolean fineGranted(Context context) {
        return context.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    public static boolean coarseGranted(Context context) {
        return context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    public static boolean anyGranted(Context context) { return fineGranted(context) || coarseGranted(context); }

    /** Android 12+ users may grant approximate location only; ask for both and handle either. */
    public static void request(Activity activity, int requestCode) {
        String[] permissions = Build.VERSION.SDK_INT >= Build.VERSION_CODES.S
                ? new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}
                : new String[]{Manifest.permission.ACCESS_FINE_LOCATION};
        activity.requestPermissions(permissions, requestCode);
    }

    /** One fresh fix, then unregister. Never keeps listening after the callback. */
    public static void current(Context context, Callback callback) {
        if (!anyGranted(context)) {
            callback.onUnavailable("Location permission is not granted.");
            return;
        }
        LocationManager manager = (LocationManager) context.getSystemService(Context.LOCATION_SERVICE);
        if (manager == null) {
            callback.onUnavailable("Location service is unavailable on this device.");
            return;
        }

        boolean fine = fineGranted(context);
        String[] providers = fine
                ? new String[]{LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER}
                : new String[]{LocationManager.NETWORK_PROVIDER};

        final Location[] last = {null};
        final String[] lastProvider = {""};
        for (String provider : providers) {
            if (!manager.isProviderEnabled(provider)) continue;
            try {
                Location known = manager.getLastKnownLocation(provider);
                if (known != null && (last[0] == null || known.getTime() > last[0].getTime())) {
                    last[0] = known;
                    lastProvider[0] = provider;
                }
            } catch (SecurityException ignored) { }
        }

        final Handler handler = new Handler(Looper.getMainLooper());
        final boolean[] done = {false};
        final LocationListener[] listener = {null};

        Runnable finishBest = () -> {
            if (done[0]) return;
            done[0] = true;
            handler.removeCallbacksAndMessages(null);
            if (listener[0] != null) {
                try { manager.removeUpdates(listener[0]); } catch (Exception ignored) { }
            }
            if (last[0] == null || !MapGeoJson.valid(last[0].getLatitude(), last[0].getLongitude())) {
                callback.onUnavailable("Your location could not be determined. Enter the address manually.");
                return;
            }
            boolean approximate = !fine || (!lastProvider[0].equals(LocationManager.GPS_PROVIDER)
                    && last[0].getAccuracy() > 500f);
            callback.onLocation(new Fix(last[0].getLatitude(), last[0].getLongitude(),
                    last[0].hasAccuracy() ? last[0].getAccuracy() : 0f,
                    LocationManager.GPS_PROVIDER.equals(lastProvider[0]) ? "gps" : "network", approximate));
        };

        handler.postDelayed(finishBest, FIX_TIMEOUT_MS);
        listener[0] = new LocationListener() {
            @Override public void onLocationChanged(Location location) {
                if (done[0] || location == null || !MapGeoJson.valid(location.getLatitude(), location.getLongitude())) return;
                last[0] = location;
                lastProvider[0] = LocationManager.GPS_PROVIDER.equals(location.getProvider())
                        ? LocationManager.GPS_PROVIDER : LocationManager.NETWORK_PROVIDER;
                finishBest.run();
            }
            @Override public void onStatusChanged(String provider, int status, Bundle extras) { }
            @Override public void onProviderEnabled(String provider) { }
            @Override public void onProviderDisabled(String provider) { }
        };

        for (String provider : providers) {
            if (!manager.isProviderEnabled(provider)) continue;
            try {
                // A single fresh fix is enough for a foreground share.
                manager.requestLocationUpdates(provider, 0L, 0f, listener[0], Looper.getMainLooper());
            } catch (SecurityException | IllegalArgumentException ignored) { }
        }
    }
}
