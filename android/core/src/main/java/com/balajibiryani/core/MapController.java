package com.balajibiryani.core;

import android.content.Context;
import android.graphics.Color;
import android.os.Bundle;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

import org.maplibre.android.camera.CameraUpdateFactory;
import org.maplibre.android.geometry.LatLng;
import org.maplibre.android.geometry.LatLngBounds;
import org.maplibre.android.maps.MapLibreMap;
import org.maplibre.android.maps.MapView;
import org.maplibre.android.maps.OnMapReadyCallback;
import org.maplibre.android.maps.Style;
import org.maplibre.android.style.expressions.Expression;
import org.maplibre.android.style.layers.CircleLayer;
import org.maplibre.android.style.layers.LineLayer;
import org.maplibre.android.style.layers.PropertyFactory;
import org.maplibre.android.style.sources.GeoJsonSource;

/**
 * Thin MapLibre wrapper shared by all four surfaces. Uses OpenStreetMap raster
 * tiles, draws only real coordinates/routes supplied by the backend, and keeps
 * all MapLibre references out of the app activities.
 */
public final class MapController implements OnMapReadyCallback {
    private static final String OSM_STYLE = "{"
            + "\"version\":8,"
            + "\"name\":\"Balaji Biryani OSM\","
            + "\"sources\":{\"osm\":{\"type\":\"raster\",\"tileSize\":256,"
            + "\"tiles\":[\"https://tile.openstreetmap.org/{z}/{x}/{y}.png\"],"
            + "\"attribution\":\"© OpenStreetMap contributors\"}},"
            + "\"layers\":[{\"id\":\"osm-raster\",\"type\":\"raster\",\"source\":\"osm\"}]"
            + "}";

    public interface TapListener { void onTap(double latitude, double longitude); }

    private final MapView view;
    private MapLibreMap map;
    private GeoJsonSource pointsSource;
    private GeoJsonSource routeSource;
    private String pendingPoints = MapGeoJson.collection();
    private String pendingRoute = MapGeoJson.collection();
    private boolean focusPending;
    private boolean styleReady;
    private TapListener tapListener;

    public MapController(Context context, MapView mapView) {
        this.view = mapView;
        this.view.getMapAsync(this);
    }

    public void setTapListener(TapListener listener) {
        this.tapListener = listener;
    }

    @Override
    public void onMapReady(MapLibreMap mapLibreMap) {
        this.map = mapLibreMap;
        map.setStyle(new Style.Builder().fromJson(OSM_STYLE), style -> {
            style.addSource(new GeoJsonSource("bb-route", MapGeoJson.collection()));
            style.addLayer(new LineLayer("bb-route-line", "bb-route").withProperties(
                    PropertyFactory.lineColor(Color.parseColor("#2563EB")),
                    PropertyFactory.lineWidth(4f),
                    PropertyFactory.lineOpacity(0.85f)));
            style.addSource(new GeoJsonSource("bb-points", MapGeoJson.collection()));
            style.addLayer(tripPointLayer());
            style.addLayer(partnerLayer());
            style.addLayer(pickerLayer());
            routeSource = style.getSourceAs("bb-route");
            pointsSource = style.getSourceAs("bb-points");
            styleReady = true;
            apply();
        });
        map.addOnMapClickListener(latLng -> {
            if (tapListener != null && latLng != null) {
                tapListener.onTap(latLng.getLatitude(), latLng.getLongitude());
            }
            return true;
        });
    }

    private CircleLayer tripPointLayer() {
        return new CircleLayer("bb-trip-points", "bb-points")
                .withFilter(Expression.in(Expression.get("kind"), Expression.literal(new String[]{"pickup", "drop"})))
                .withProperties(
                        PropertyFactory.circleColor(Expression.match(Expression.get("kind"),
                                Expression.literal("#9CA3AF"),
                                Expression.stop("pickup", Expression.literal("#16A34A")),
                                Expression.stop("drop", Expression.literal("#DC2626")))),
                        PropertyFactory.circleRadius(7f),
                        PropertyFactory.circleStrokeColor(Color.WHITE),
                        PropertyFactory.circleStrokeWidth(2f));
    }

    private CircleLayer partnerLayer() {
        return new CircleLayer("bb-partner", "bb-points")
                .withFilter(Expression.eq(Expression.get("kind"), Expression.literal("partner")))
                .withProperties(
                        PropertyFactory.circleColor(Expression.match(Expression.get("stale"),
                                Expression.literal("#7C3AED"),
                                Expression.stop("true", Expression.literal("#9CA3AF")))),
                        PropertyFactory.circleRadius(9f),
                        PropertyFactory.circleStrokeColor(Color.WHITE),
                        PropertyFactory.circleStrokeWidth(2f));
    }

    private CircleLayer pickerLayer() {
        return new CircleLayer("bb-picker", "bb-points")
                .withFilter(Expression.eq(Expression.get("kind"), Expression.literal("picker")))
                .withProperties(
                        PropertyFactory.circleColor(Color.parseColor("#EA580C")),
                        PropertyFactory.circleRadius(9f),
                        PropertyFactory.circleStrokeColor(Color.WHITE),
                        PropertyFactory.circleStrokeWidth(3f));
    }

    /** Replaces all markers/route with the current scoped tracking payload. */
    public void setTrip(JSONObject tracking) {
        pendingPoints = MapGeoJson.collection(MapGeoJson.trackingPoints(tracking));
        String geometry = MapGeoJson.routeGeometry(tracking);
        pendingRoute = geometry.isEmpty() ? MapGeoJson.collection() : routeCollection(geometry);
        focusPending = true;
        apply();
    }

    /** The address pin can be moved by tapping the map or using device location. */
    public void setPicker(double latitude, double longitude) {
        JSONArray features = new JSONArray();
        if (MapGeoJson.valid(latitude, longitude)) {
            features.put(MapGeoJson.point("picker", latitude, longitude, new JSONObject()));
        }
        pendingPoints = MapGeoJson.collection(features);
        pendingRoute = MapGeoJson.collection();
        focusPending = true;
        apply();
    }

    public void clear() {
        pendingPoints = MapGeoJson.collection();
        pendingRoute = MapGeoJson.collection();
        apply();
    }

    private static String routeCollection(String geometry) {
        try {
            JSONArray features = new JSONArray();
            features.put(MapGeoJson.feature(new JSONObject(geometry), new JSONObject()));
            return MapGeoJson.collection(features);
        } catch (Exception e) {
            return MapGeoJson.collection();
        }
    }

    private void apply() {
        if (!styleReady || pointsSource == null || routeSource == null) return;
        try {
            pointsSource.setGeoJson(pendingPoints);
            routeSource.setGeoJson(pendingRoute);
            if (focusPending) {
                focusPending = false;
                focusOnFeatures();
            }
        } catch (Exception ignored) { }
    }

    private void focusOnFeatures() {
        if (map == null) return;
        List<LatLng> coordinates = new ArrayList<>();
        try {
            JSONArray features = new JSONObject(pendingPoints).optJSONArray("features");
            if (features == null) return;
            for (int i = 0; i < features.length(); i++) {
                JSONObject feature = features.optJSONObject(i);
                if (feature == null) continue;
                JSONArray pair = feature.optJSONObject("geometry").optJSONArray("coordinates");
                double lng = pair.optDouble(0, Double.NaN), lat = pair.optDouble(1, Double.NaN);
                if (MapGeoJson.valid(lat, lng)) coordinates.add(new LatLng(lat, lng));
            }
        } catch (Exception ignored) { return; }
        if (coordinates.isEmpty()) return;
        if (coordinates.size() == 1) {
            map.easeCamera(CameraUpdateFactory.newLatLngZoom(coordinates.get(0), 15));
            return;
        }
        double minLat = 90, minLng = 180, maxLat = -90, maxLng = -180;
        for (LatLng point : coordinates) {
            minLat = Math.min(minLat, point.getLatitude());
            maxLat = Math.max(maxLat, point.getLatitude());
            minLng = Math.min(minLng, point.getLongitude());
            maxLng = Math.max(maxLng, point.getLongitude());
        }
        try {
            LatLngBounds bounds = LatLngBounds.from(minLat, minLng, maxLat, maxLng);
            map.easeCamera(CameraUpdateFactory.newLatLngBounds(bounds, 72));
        } catch (Exception ignored) { }
    }

    public void focus(double latitude, double longitude) {
        if (map != null && MapGeoJson.valid(latitude, longitude)) {
            map.easeCamera(CameraUpdateFactory.newLatLngZoom(new LatLng(latitude, longitude), 15));
        }
    }

    // MapView lifecycle must be forwarded from the hosting activity.
    public void onCreate(Bundle state) { view.onCreate(state); }
    public void onStart() { view.onStart(); }
    public void onResume() { view.onResume(); }
    public void onPause() { view.onPause(); }
    public void onStop() { view.onStop(); }
    public void onDestroy() { view.onDestroy(); }
    public void onLowMemory() { view.onLowMemory(); }
    public void onSaveInstanceState(Bundle state) { view.onSaveInstanceState(state); }
}
