package com.balajibiryani.delivery;

import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.net.ConnectivityManager;
import android.net.NetworkInfo;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Bg;
import com.balajibiryani.core.DeviceLocation;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.MapController;
import com.balajibiryani.core.MapGeoJson;
import com.balajibiryani.core.TripTracker;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

import org.maplibre.android.maps.MapView;

/**
 * Assignment flow: accept/reject, OSM map navigation, foreground GPS sharing,
 * pickup, OTP proof and failure. Location is shared only while this screen is
 * open, permission is granted, the network is online and the delivery is active.
 */
public final class AssignmentDetailActivity extends ApiActivity {
    private static final int FORM = 71;
    private static final int LOCATION_PERMISSION = 4302;
    private static final long UPLOAD_INTERVAL_MS = 10000L;
    private static final double MAX_SHAREABLE_ACCURACY_M = 200.0;

    private JSONObject assignment = new JSONObject();
    private String failedAssignmentId = "";
    private JSONObject order = new JSONObject();
    private JSONObject latestTracking = new JSONObject();

    private MapView mapView;
    private MapController mapController;
    private LinearLayout mapCard;
    private TextView trackingText;
    private TextView gpsText;
    private Button pickupNav;
    private Button dropNav;
    private TripTracker tracker;

    private final Handler gpsHandler = new Handler(Looper.getMainLooper());
    private final Runnable gpsTick = this::uploadLoop;
    private boolean gpsRunning;
    private boolean locationBusy;

    private void uploadLoop() {
        if (!gpsRunning) return;
        uploadLocation();
        gpsHandler.postDelayed(gpsTick, UPLOAD_INTERVAL_MS);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Assignment" : extra("title"), "Pickup, navigate, deliver");
        assignment = jsonExtra("item");

        mapCard = Ui.card(this);
        trackingText = Ui.text(this, "Waiting for the assigned delivery details.", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        mapCard.addView(trackingText);
        gpsText = Ui.text(this, "Live location is off.", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        mapCard.addView(gpsText);
        pickupNav = Ui.button(this, "Navigate to pickup", true);
        pickupNav.setEnabled(false);
        pickupNav.setOnClickListener(v -> navigateTo(latestTracking.optJSONObject("pickup"), "Pickup"));
        mapCard.addView(pickupNav);
        dropNav = Ui.button(this, "Navigate to delivery", false);
        dropNav.setEnabled(false);
        dropNav.setOnClickListener(v -> navigateTo(dropPoint(), "Delivery"));
        mapCard.addView(dropNav);
        mapView = new MapView(this);
        mapView.setLayoutParams(new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                Ui.dp(this, 250)));
        mapCard.addView(mapView);
        mapView.onCreate(savedInstanceState);
        mapController = new MapController(this, mapView);

        tracker = new TripTracker(this, "", new TripTracker.Listener() {
            @Override public void onUpdate(JSONObject payload) {
                latestTracking = payload;
                if (isTerminal(Json.str(payload, "status"))) {
                    stopLocationUploader("This delivery is closed. Live location has stopped.");
                }
                renderTracking(payload);
            }
            @Override public void onError(AppError error) {
                trackingText.setText("Live tracking is unavailable right now. Refresh to try again.");
            }
        });
        load();
    }

    private void load() {
        String orderId = Json.str(assignment, "order_id");
        String assignmentId = Json.str(assignment, "id");
        if (orderId.isEmpty() && !assignmentId.isEmpty() && !assignmentId.equals(failedAssignmentId)) {
            // Deep link with an assignment id only: resolve it from the scoped lists.
            runApi(() -> new Object[]{
                            ApiClient.get(this).get("/delivery/assignments?status=OFFERED"),
                            ApiClient.get(this).get("/delivery/assignments?status=ACCEPTED"),
                            ApiClient.get(this).get("/delivery/assignments?status=PICKED_UP"),
                            ApiClient.get(this).get("/delivery/assignments?status=FAILED_DELIVERY")},
                    parts -> {
                        for (Object part : parts) {
                            for (JSONObject row : Json.objects(part)) {
                                if (assignmentId.equals(Json.str(row, "id"))) {
                                    assignment = row;
                                    break;
                                }
                            }
                        }
                        if (Json.str(assignment, "order_id").isEmpty()) {
                            failedAssignmentId = assignmentId;
                            toast("That assignment is no longer available.");
                        }
                        load();
                    }, this::load);
            return;
        }
        if (Json.str(assignment, "id").isEmpty() && !orderId.isEmpty()) {
            runApi(() -> ApiClient.get(this).get(ApiClient.query("/delivery/assignments",
                    "status", "OFFERED")), data -> {
                for (JSONObject a : Json.objects(data)) {
                    if (orderId.equals(Json.str(a, "order_id"))) { assignment = a; break; }
                }
                render();
            }, this::load);
        } else render();
        if (!orderId.isEmpty()) {
            runQuiet(() -> ApiClient.get(this).get("/orders/" + orderId), data -> {
                order = Json.object(data);
                String deliveryId = Json.str(order, "delivery_id");
                JSONObject delivery = order.optJSONObject("delivery");
                if (deliveryId.isEmpty() && delivery != null) deliveryId = Json.str(delivery, "id");
                if (!deliveryId.isEmpty() && Json.str(assignment, "id").isEmpty()) {
                    try {
                        JSONObject merged = new JSONObject(assignment.toString());
                        merged.put("id", deliveryId);
                        if (delivery != null && Json.str(merged, "status").isEmpty()) {
                            merged.put("status", Json.str(delivery, "status"));
                        }
                        assignment = merged;
                    } catch (Exception ignored) { }
                }
                render();
            });
        }
    }

    private void render() {
        root.removeAllViews();
        String status = Json.str(assignment, "status");
        sub("Assignment " + Json.str(assignment, "id") + " - " + Json.title(status));
        LinearLayout card = Ui.card(this);
        Ui.addPair(this, card, "Order", Json.str(assignment, "order_id", "public_id"));
        Ui.addPair(this, card, "Status", Json.title(status));
        Ui.addPair(this, card, "Assigned", Json.str(assignment, "created_at"));
        if (order.length() > 0) {
            Ui.addPair(this, card, "Collect from", Json.str(order, "restaurant_name", "restaurant_id"));
            Ui.addPair(this, card, "Deliver to", Json.addressText(addressSnapshot()));
        }
        root.addView(card);

        Ui.section(this, root, "Map and live status");
        renderTracking(latestTracking);
        root.addView(mapCard);

        String id = Json.str(assignment, "id");
        if (!id.isEmpty()) {
            tracker.setPath("/delivery/assignments/" + id + "/tracking");
        }

        Ui.section(this, root, "Live location sharing");
        if (activeDelivery()) {
            String label = gpsRunning ? "Live location is on" : (
                    DeviceLocation.anyGranted(this)
                            ? "Start sharing my location"
                            : "Enable location permission");
            Button share = Ui.button(this, label, true);
            share.setOnClickListener(v -> enableLocation());
            root.addView(share);
            root.addView(Ui.text(this,
                    "Your position is sent every 10 seconds only while this screen is open and the delivery is active.",
                    13, false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        } else {
            root.addView(Ui.text(this,
                    "Location sharing starts after you accept an assignment and stops when the delivery closes.",
                    13, false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }

        Ui.section(this, root, "Delivery steps");
        if ("OFFERED".equals(status)) {
            Button accept = Ui.button(this, "Accept assignment", true);
            accept.setOnClickListener(v -> changeAssignment("/accept", new JSONObject(), true));
            root.addView(accept);
            Button reject = Ui.button(this, "Reject", false);
            reject.setOnClickListener(v -> openForm("reject_assignment", "Reject assignment", "/reject"));
            root.addView(reject);
        } else if ("ACCEPTED".equals(status) || "ASSIGNED".equals(status)) {
            Button pickup = Ui.button(this, "Confirm pickup", true);
            pickup.setOnClickListener(v -> deliveryAction("/pickup", new JSONObject(), "PICKED_UP"));
            root.addView(pickup);
            Button fail = Ui.button(this, "Failed delivery attempt", false);
            fail.setOnClickListener(v -> openForm("failure_reason", "Failed attempt", "/fail"));
            root.addView(fail);
        } else if ("PICKED_UP".equals(status)) {
            Button delivered = Ui.button(this, "Mark delivered (OTP)", true);
            delivered.setOnClickListener(v -> deliveredDialog());
            root.addView(delivered);
            Button fail = Ui.button(this, "Failed delivery attempt", false);
            fail.setOnClickListener(v -> openForm("failure_reason", "Failed attempt", "/fail"));
            root.addView(fail);
        }
        Button callCustomer = Ui.button(this, "Call customer", false);
        callCustomer.setOnClickListener(v -> openOrderContacts(Json.str(assignment, "order_id")));
        root.addView(callCustomer);
        Button refresh = Ui.button(this, "Refresh", false);
        refresh.setOnClickListener(v -> load());
        root.addView(refresh);
    }

    private JSONObject addressSnapshot() {
        JSONObject snapshot = order.optJSONObject("address_snapshot_json");
        if (snapshot == null || snapshot.length() == 0) snapshot = order.optJSONObject("address_snapshot");
        return snapshot == null ? new JSONObject() : snapshot;
    }

    private JSONObject dropPoint() {
        JSONObject drop = latestTracking.optJSONObject("drop");
        if (drop == null || !MapGeoJson.valid(MapGeoJson.lat(drop), MapGeoJson.lng(drop))) {
            JSONObject snapshot = addressSnapshot();
            if (MapGeoJson.valid(MapGeoJson.lat(snapshot), MapGeoJson.lng(snapshot))) return snapshot;
        }
        return drop;
    }

    private void renderTracking(JSONObject payload) {
        if (mapController == null || trackingText == null) return;
        JSONObject pickup = payload == null ? null : payload.optJSONObject("pickup");
        JSONObject drop = dropPoint();
        pickupNav.setEnabled(pickup != null && MapGeoJson.valid(MapGeoJson.lat(pickup), MapGeoJson.lng(pickup)));
        dropNav.setEnabled(drop != null && MapGeoJson.valid(MapGeoJson.lat(drop), MapGeoJson.lng(drop)));

        if (payload == null || payload.length() == 0) {
            trackingText.setText("Waiting for the assigned order and route.");
            mapController.clear();
            return;
        }
        StringBuilder text = new StringBuilder();
        text.append("Order ").append(Json.str(payload, "order_public_id", "order_id"))
                .append(" · ").append(Json.title(Json.str(payload, "status")));
        JSONObject route = payload.optJSONObject("route");
        if (route != null && Json.bool(route, "available")) {
            String distance = MapGeoJson.distanceText(MapGeoJson.number(route.opt("distance_m")));
            if (!distance.isEmpty()) text.append("\nRoute distance: ").append(distance);
        } else if (pickup != null && drop != null) {
            String straight = MapGeoJson.distanceText(MapGeoJson.distanceMeters(pickup, drop));
            if (!straight.isEmpty()) text.append("\nStraight-line only (routing unavailable): ").append(straight);
        }
        String eta = Json.str(payload, "eta_minutes");
        if (!eta.isEmpty()) {
            text.append("\nETA: ").append(eta).append(" min (")
                    .append(Json.str(payload, "eta_basis", "unavailable")).append(")");
        }
        JSONObject location = payload.optJSONObject("location");
        boolean available = location != null && Json.bool(location, "available")
                && MapGeoJson.valid(MapGeoJson.lat(location), MapGeoJson.lng(location));
        if (available) {
            String remaining = MapGeoJson.distanceText(MapGeoJson.distanceMeters(location, drop));
            if (!remaining.isEmpty()) text.append("\nDistance to drop (straight line): ").append(remaining);
            text.append("\nLast position: ").append(Json.str(location, "recorded_at", "unknown"))
                    .append(" · ").append(Json.bool(location, "is_stale") ? "STALE" : "Live");
            if (Json.bool(location, "is_approximate")) text.append(" · approximate");
        } else {
            text.append("\nNo partner position shared yet.");
        }
        trackingText.setText(text.toString());
        mapController.setTrip(payload);
    }

    private void navigateTo(JSONObject point, String label) {
        if (point == null || !MapGeoJson.valid(MapGeoJson.lat(point), MapGeoJson.lng(point))) {
            toast("This stop does not have confirmed coordinates.");
            return;
        }
        double lat = MapGeoJson.lat(point), lng = MapGeoJson.lng(point);
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("geo:" + lat + "," + lng
                    + "?q=" + lat + "," + lng + "(" + Uri.encode(label) + ")")));
        } catch (Exception e) {
            toast("No maps app is installed on this device.");
        }
    }

    private boolean activeDelivery() {
        String status = Json.str(assignment, "status");
        return !Json.str(assignment, "id").isEmpty()
                && ("ACCEPTED".equals(status) || "ASSIGNED".equals(status) || "PICKED_UP".equals(status));
    }

    private static boolean isTerminal(String status) {
        return "DELIVERED".equals(status) || "CANCELLED".equals(status)
                || "REJECTED".equals(status) || "FAILED_DELIVERY".equals(status)
                || "FAILED".equals(status);
    }

    private boolean online() {
        ConnectivityManager manager = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        if (manager == null) return false;
        NetworkInfo info = manager.getActiveNetworkInfo();
        return info != null && info.isConnected();
    }

    private void enableLocation() {
        if (!activeDelivery()) {
            toast("Accept the assignment before sharing location.");
            return;
        }
        if (!online()) {
            gpsText.setText("Offline. Location will resume when the network is back.");
            return;
        }
        if (!DeviceLocation.anyGranted(this)) {
            requestLocationPermission();
            return;
        }
        startLocationUploader();
    }

    private void requestLocationPermission() {
        new AlertDialog.Builder(this).setTitle("Share live location?")
                .setMessage("We use Android location only while this delivery is active and this screen is open. "
                        + "Approximate location is accepted but labelled; denial still leaves navigation and "
                        + "pickup/delivery confirmation available.")
                .setPositiveButton("Continue", (d, w) -> DeviceLocation.request(this, LOCATION_PERMISSION))
                .setNegativeButton("Not now", (d, w) -> gpsText.setText(
                        "Location permission not granted. Navigation and delivery steps still work."))
                .show();
    }

    private void startLocationUploader() {
        if (!activeDelivery() || !online() || !DeviceLocation.anyGranted(this)) {
            gpsText.setText("Live location needs an active delivery, permission and network connection.");
            return;
        }
        if (gpsRunning) return;
        gpsRunning = true;
        gpsText.setText("Sharing location every 10 seconds while this screen is open.");
        uploadLocation();
        gpsHandler.postDelayed(gpsTick, UPLOAD_INTERVAL_MS);
    }

    private void stopLocationUploader(String reason) {
        gpsRunning = false;
        gpsHandler.removeCallbacks(gpsTick);
        if (reason != null && !reason.isEmpty() && gpsText != null) gpsText.setText(reason);
    }

    private void uploadLocation() {
        if (!gpsRunning || locationBusy || !activeDelivery() || !online()
                || !DeviceLocation.anyGranted(this)) return;
        locationBusy = true;
        DeviceLocation.current(this, new DeviceLocation.Callback() {
            @Override public void onLocation(final DeviceLocation.Fix fix) {
                locationBusy = false;
                if (!gpsRunning || fix == null) return;
                if (fix.accuracy > MAX_SHAREABLE_ACCURACY_M) {
                    gpsText.setText((fix.approximate ? "Approximate" : "Weak")
                            + " location accuracy " + Math.round(fix.accuracy)
                            + " m is too poor to share. Move outdoors and try again.");
                    return;
                }
                JSONObject body = new JSONObject();
                try {
                    body.put("latitude", fix.latitude);
                    body.put("longitude", fix.longitude);
                    body.put("accuracy_m", fix.accuracy);
                    body.put("source", fix.source);
                } catch (Exception e) {
                    gpsText.setText("Could not prepare the location update.");
                    return;
                }
                final String id = Json.str(assignment, "id");
                Bg.run(() -> ApiClient.get(AssignmentDetailActivity.this)
                                .post("/delivery/assignments/" + id + "/location", body),
                        result -> {
                            if (!gpsRunning) return;
                            gpsText.setText((fix.approximate ? "Approximate location" : "Location")
                                    + " shared at " + fix.recordedAt + " (accuracy "
                                    + Math.round(fix.accuracy) + " m).");
                            if (tracker != null) tracker.refresh();
                        },
                        error -> {
                            if (!gpsRunning) return;
                            gpsText.setText("Location not shared: " + error.getMessage());
                            if (error.status == 404 || error.status == 409) {
                                stopLocationUploader("This delivery is no longer active. Live location stopped.");
                            }
                        });
            }

            @Override public void onUnavailable(String reason) {
                locationBusy = false;
                if (gpsText != null) gpsText.setText(reason == null ? "Location unavailable." : reason);
            }
        });
    }

    private void changeAssignment(String suffix, JSONObject body, boolean accept) {
        String id = Json.str(assignment, "id");
        runApi(() -> ApiClient.get(this).post("/delivery/assignments/" + id + suffix, body), result -> {
            JSONObject data = Json.object(result);
            String deliveryId = Json.str(data, "delivery_id");
            if (deliveryId.isEmpty() && data.optJSONObject("delivery") != null) {
                deliveryId = Json.str(data.optJSONObject("delivery"), "id");
            }
            if (!deliveryId.isEmpty()) {
                try { assignment.put("delivery_id", deliveryId); } catch (Exception ignored) { }
            }
            if (accept) {
                assignment = merge(assignment, data);
                try { assignment.put("status", "ACCEPTED"); } catch (Exception ignored) { }
            }
            toast(accept ? "Assignment accepted." : "Assignment updated.");
            render();
            if (accept) enableLocation();
        }, null);
    }

    private JSONObject merge(JSONObject original, JSONObject data) {
        JSONObject out = new JSONObject();
        java.util.Iterator<String> keys = original.keys();
        while (keys.hasNext()) {
            String k = keys.next();
            try { out.put(k, original.opt(k)); } catch (Exception ignored) { }
        }
        keys = data.keys();
        while (keys.hasNext()) {
            String k = keys.next();
            if ("delivery".equals(k) && data.opt(k) instanceof JSONObject) {
                // Keep delivery metadata separate; delivery_id is extracted above.
                continue;
            }
            try { out.put(k, data.opt(k)); } catch (Exception ignored) { }
        }
        return out;
    }

    private String deliveryId() {
        String id = Json.str(assignment, "delivery_id", "deliveryId");
        if (id.isEmpty() && assignment.optJSONObject("delivery") != null) {
            id = Json.str(assignment.optJSONObject("delivery"), "id");
        }
        return id;
    }

    private void deliveryAction(String suffix, JSONObject body) {
        deliveryAction(suffix, body, "");
    }

    private void deliveryAction(String suffix, JSONObject body, String localStatus) {
        String id = deliveryId();
        if (id.isEmpty()) {
            showFriendlyError(AppError.friendly("The delivery reference is not available yet. Refresh the assignment."), null);
            return;
        }
        runApi(() -> ApiClient.get(this).post("/deliveries/" + id + suffix, body),
                result -> {
                    toast("Updated.");
                    if (!localStatus.isEmpty()) {
                        try { assignment.put("status", localStatus); } catch (Exception ignored) { }
                        render();
                    } else {
                        stopLocationUploader("Live location stopped for this delivery.");
                        load();
                    }
                }, null);
    }

    private void deliveredDialog() {
        if (deliveryId().isEmpty()) {
            showFriendlyError(AppError.friendly("The delivery reference is not available yet. Refresh the assignment."), null);
            return;
        }
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(Ui.dp(this, 18), Ui.dp(this, 12), Ui.dp(this, 18), Ui.dp(this, 12));
        form.addView(Ui.label(this, "Delivery OTP given by the customer"));
        EditText otp = Ui.edit(this, "OTP", "", false, false);
        otp.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        form.addView(otp);
        form.addView(Ui.label(this, "Proof note (optional)"));
        EditText note = Ui.edit(this, "Proof note", "", false, true);
        form.addView(note);
        new AlertDialog.Builder(this).setTitle("Confirm delivery")
                .setView(form)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Confirm", (d, w) -> {
                    try {
                        JSONObject body = new JSONObject();
                        body.put("delivery_otp", otp.getText().toString().trim());
                        String n = note.getText().toString().trim();
                        if (!n.isEmpty()) body.put("proof_note", n);
                        deliveryAction("/delivered", body);
                    } catch (Exception e) {
                        showFriendlyError(AppError.friendly("Please enter the OTP."), null);
                    }
                }).show();
    }

    private void openForm(String preset, String title, String suffix) {
        Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
        i.putExtra("fieldsPreset", preset);
        i.putExtra("title", title);
        i.putExtra("id", Json.str(assignment, "id"));
        i.putExtra("successMessage", "Recorded.");
        if ("/reject".equals(suffix)) {
            i.putExtra("endpoint", "/delivery/assignments/{id}/reject");
        } else {
            String delivery = deliveryId();
            if (delivery.isEmpty()) {
                showFriendlyError(AppError.friendly("The delivery reference is not available yet."), null);
                return;
            }
            i.putExtra("endpoint", "/deliveries/" + delivery + suffix);
        }
        startActivityForResult(i, FORM);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != LOCATION_PERMISSION) return;
        if (DeviceLocation.anyGranted(this)) {
            startLocationUploader();
        } else {
            gpsText.setText("Location permission denied. You can still navigate and confirm steps manually.");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FORM && resultCode == RESULT_OK) load();
    }

    @Override protected void onStart() { super.onStart(); if (mapController != null) mapController.onStart(); }
    @Override protected void onResume() {
        super.onResume();
        if (mapController != null) mapController.onResume();
        if (tracker != null) tracker.start();
        if (activeDelivery() && online() && DeviceLocation.anyGranted(this)) startLocationUploader();
    }
    @Override protected void onPause() {
        stopLocationUploader("Live location stopped while the app was in the background.");
        if (tracker != null) tracker.stop();
        if (mapController != null) mapController.onPause();
        super.onPause();
    }
    @Override protected void onStop() { if (mapController != null) mapController.onStop(); super.onStop(); }
    @Override protected void onDestroy() {
        stopLocationUploader(null);
        if (tracker != null) tracker.stop();
        if (mapController != null) mapController.onDestroy();
        super.onDestroy();
    }
    @Override public void onLowMemory() { if (mapController != null) mapController.onLowMemory(); super.onLowMemory(); }
    @Override protected void onSaveInstanceState(Bundle state) {
        if (mapController != null) mapController.onSaveInstanceState(state);
        super.onSaveInstanceState(state);
    }
}
