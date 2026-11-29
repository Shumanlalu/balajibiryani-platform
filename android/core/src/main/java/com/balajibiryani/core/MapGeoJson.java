package com.balajibiryani.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.Locale;

/** Builds the small GeoJSON payloads used by MapLibre. No map vendor SDK needed. */
public final class MapGeoJson {
    private MapGeoJson() {}

    public static boolean valid(double lat, double lng) {
        return lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180 && lat == lat && lng == lng;
    }

    public static double lat(Object coordinate) {
        if (!(coordinate instanceof JSONObject)) return Double.NaN;
        JSONObject c = (JSONObject) coordinate;
        Object value = c.opt("latitude");
        if (value == null || value == JSONObject.NULL) value = c.opt("lat");
        return number(value);
    }

    public static double lng(Object coordinate) {
        if (!(coordinate instanceof JSONObject)) return Double.NaN;
        JSONObject c = (JSONObject) coordinate;
        Object value = c.opt("longitude");
        if (value == null || value == JSONObject.NULL) value = c.opt("lng");
        return number(value);
    }

    public static double number(Object value) {
        if (value == null || value == JSONObject.NULL) return Double.NaN;
        if (value instanceof Number) return ((Number) value).doubleValue();
        try { return Double.parseDouble(String.valueOf(value).trim()); }
        catch (Exception e) { return Double.NaN; }
    }

    /** Straight-line distance between two real coordinates, in metres. */
    public static double distanceMeters(JSONObject a, JSONObject b) {
        if (a == null || b == null) return Double.NaN;
        double lat1 = lat(a), lng1 = lng(a), lat2 = lat(b), lng2 = lng(b);
        if (!valid(lat1, lng1) || !valid(lat2, lng2)) return Double.NaN;
        double radius = 6371000.0;
        double p1 = Math.toRadians(lat1), p2 = Math.toRadians(lat2);
        double dp = Math.toRadians(lat2 - lat1), dl = Math.toRadians(lng2 - lng1);
        double h = Math.sin(dp / 2) * Math.sin(dp / 2)
                + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) * Math.sin(dl / 2);
        return 2 * radius * Math.asin(Math.min(1.0, Math.sqrt(h)));
    }

    public static String distanceText(double meters) {
        if (Double.isNaN(meters) || Double.isInfinite(meters) || meters < 0) return "";
        return meters < 1000
                ? Math.round(meters) + " m"
                : String.format(Locale.US, "%.1f km", meters / 1000.0);
    }

    public static JSONObject point(String kind, double latitude, double longitude, JSONObject properties) {
        JSONObject feature = new JSONObject();
        JSONObject geometry = new JSONObject();
        JSONArray coordinates = new JSONArray();
        try {
            coordinates.put(longitude).put(latitude);
            geometry.put("type", "Point").put("coordinates", coordinates);
            JSONObject props = properties == null ? new JSONObject() : new JSONObject(properties.toString());
            props.put("kind", kind);
            feature.put("type", "Feature").put("geometry", geometry).put("properties", props);
        } catch (Exception ignored) { }
        return feature;
    }

    public static JSONObject feature(Object geometry, JSONObject properties) {
        JSONObject feature = new JSONObject();
        try {
            JSONObject props = properties == null ? new JSONObject() : new JSONObject(properties.toString());
            feature.put("type", "Feature").put("geometry", geometry).put("properties", props);
        } catch (Exception ignored) { }
        return feature;
    }

    public static String collection() { return collection(new JSONArray()); }

    public static String collection(JSONArray features) {
        JSONObject collection = new JSONObject();
        try {
            collection.put("type", "FeatureCollection")
                    .put("features", features == null ? new JSONArray() : features);
        } catch (Exception ignored) { }
        return collection.toString();
    }

    /** Converts a tracking payload into point features; no fake positions are created. */
    public static JSONArray trackingPoints(JSONObject tracking) {
        JSONArray features = new JSONArray();
        if (tracking == null) return features;
        JSONObject label = new JSONObject();
        try {
            label.put("order", Json.str(tracking, "order_public_id", "order_id"));
            label.put("status", Json.str(tracking, "status"));
        } catch (Exception ignored) { }
        addIfValid(features, "pickup", tracking.optJSONObject("pickup"), label);
        addIfValid(features, "drop", tracking.optJSONObject("drop"), label);

        JSONObject location = tracking.optJSONObject("location");
        if (location != null && Json.bool(location, "available", "is_available")) {
            JSONObject props = new JSONObject();
            try {
                for (String key : new String[]{"order", "status"}) props.put(key, label.opt(key));
                props.put("accuracy", Json.str(location, "accuracy_m"));
                props.put("stale", Json.bool(location, "is_stale") ? "true" : "false");
                props.put("recorded", Json.str(location, "recorded_at"));
            } catch (Exception ignored) { }
            addIfValid(features, "partner", location, props);
        }
        return features;
    }

    private static void addIfValid(JSONArray features, String kind, Object coordinate, JSONObject properties) {
        if (!(coordinate instanceof JSONObject)) return;
        double lat = lat(coordinate), lng = lng(coordinate);
        if (valid(lat, lng)) features.put(point(kind, lat, lng, properties));
    }

    /** Only a real router geometry is drawn; unavailable/fallback routes stay hidden. */
    public static String routeGeometry(JSONObject tracking) {
        if (tracking == null) return "";
        JSONObject route = tracking.optJSONObject("route");
        if (route == null || !Json.bool(route, "available", "is_available")) return "";
        Object geometry = route.opt("geometry");
        if (!(geometry instanceof JSONObject)) return "";
        return geometry.toString();
    }
}
