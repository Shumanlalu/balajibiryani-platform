package com.balajibiryani.restaurant;

import android.content.Intent;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.MapController;
import com.balajibiryani.core.MapGeoJson;
import com.balajibiryani.core.TripTracker;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

import org.maplibre.android.maps.MapView;

/** Kitchen order detail with scoped delivery tracking and accept / prepare / ready actions. */
public final class RestaurantOrderActivity extends ApiActivity {
    private JSONObject order = new JSONObject();
    private JSONObject latestTracking = new JSONObject();

    private MapView mapView;
    private MapController mapController;
    private LinearLayout mapCard;
    private TextView trackingText;
    private TripTracker tracker;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Order" : extra("title"), "Kitchen actions");
        mapCard = Ui.card(this);
        trackingText = Ui.text(this, "Waiting for delivery tracking.", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        mapCard.addView(trackingText);
        mapView = new MapView(this);
        mapView.setLayoutParams(new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                Ui.dp(this, 250)));
        mapCard.addView(mapView);
        mapView.onCreate(savedInstanceState);
        mapController = new MapController(this, mapView);
        tracker = new TripTracker(this, "/restaurant/orders/" + extra("id") + "/tracking",
                new TripTracker.Listener() {
                    @Override public void onUpdate(JSONObject payload) {
                        latestTracking = payload;
                        renderTracking(payload);
                    }
                    @Override public void onError(AppError error) {
                        trackingText.setText("Delivery tracking is unavailable right now. Refresh to retry.");
                    }
                });
        load();
    }

    private void load() {
        String id = extra("id");
        runApi(() -> new Object[]{
                        ApiClient.get(this).get("/orders/" + id),
                        ApiClient.get(this).get("/orders/" + id + "/events")},
                parts -> {
                    order = Json.object(parts[0]);
                    render(parts[1]);
                }, this::load);
    }

    private void render(Object events) {
        root.removeAllViews();
        String status = Json.str(order, "status");
        sub("Status: " + Json.title(status));
        LinearLayout card = Ui.card(this);
        Ui.addPair(this, card, "Order", Json.str(order, "public_id", "id"));
        Ui.addPair(this, card, "Status", Json.title(status));
        Ui.addPair(this, card, "Scheduled", Json.str(order, "scheduled_for"));
        Ui.addPair(this, card, "Total", Json.money(order, "total_cents"));
        root.addView(card);

        Ui.section(this, root, "Items");
        for (JSONObject item : Json.objects(order.opt("items"))) {
            LinearLayout line = Ui.card(this);
            line.addView(Ui.text(this, Json.str(item, "name_snapshot", "name"), 15, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, line, "Quantity", Json.str(item, "quantity"));
            Ui.addPair(this, line, "Options", Json.str(item, "options_json"));
            root.addView(line);
        }

        Ui.section(this, root, "Delivery tracking");
        renderTracking(latestTracking);
        root.addView(mapCard);

        Ui.section(this, root, "Events");
        for (JSONObject event : Json.objects(events)) {
            LinearLine(event);
        }
        Ui.section(this, root, "Actions");
        if ("PENDING_APPROVAL".equals(status)) {
            root.addView(Ui.text(this, "Awaiting admin approval. This order will appear here once approved.", 14, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
        if ("APPROVED".equals(status)) action("Start preparing", "/orders/{id}/prepare");
        if ("PREPARING".equals(status)) action("Mark ready for pickup", "/orders/{id}/ready");
        Button call = Ui.button(this, "Call customer", false);
        call.setOnClickListener(v -> openOrderContacts(Json.str(order, "id", "public_id")));
        root.addView(call);
        Button refresh = Ui.button(this, "Refresh", false);
        refresh.setOnClickListener(v -> load());
        root.addView(refresh);
    }

    private void renderTracking(JSONObject payload) {
        if (mapController == null || trackingText == null) return;
        if (payload == null || payload.length() == 0) {
            trackingText.setText("No assigned partner position yet. Tracking appears after assignment.");
            mapController.clear();
            return;
        }
        StringBuilder text = new StringBuilder();
        text.append("Status: ").append(Json.title(Json.str(payload, "status")));
        JSONObject partner = payload.optJSONObject("partner");
        String partnerName = Json.str(partner, "name", "id");
        if (partnerName.isEmpty()) partnerName = Json.str(payload.optJSONObject("location"), "partner_name");
        if (!partnerName.isEmpty()) text.append("\nRider: ").append(partnerName);

        JSONObject route = payload.optJSONObject("route");
        if (route != null && Json.bool(route, "available")) {
            String distance = MapGeoJson.distanceText(MapGeoJson.number(route.opt("distance_m")));
            if (!distance.isEmpty()) text.append("\nRoute distance: ").append(distance);
        }
        String eta = Json.str(payload, "eta_minutes");
        if (!eta.isEmpty()) {
            text.append("\nETA: ").append(eta).append(" min (")
                    .append(Json.str(payload, "eta_basis", "unavailable")).append(")");
        }
        JSONObject location = payload.optJSONObject("location");
        if (location != null && Json.bool(location, "available")) {
            JSONObject pickup = payload.optJSONObject("pickup");
            JSONObject drop = payload.optJSONObject("drop");
            JSONObject target = "PICKED_UP".equals(Json.str(payload, "status")) ? drop : pickup;
            String remaining = MapGeoJson.distanceText(MapGeoJson.distanceMeters(location, target));
            if (!remaining.isEmpty()) {
                text.append("\nRider to ").append(target == drop ? "customer" : "pickup")
                        .append(" (straight line): ").append(remaining);
            }
            text.append("\nLast update: ").append(Json.str(location, "recorded_at", "unknown"))
                    .append(" · ").append(Json.bool(location, "is_stale") ? "STALE" : "Live");
            if (Json.bool(location, "is_approximate")) text.append(" · approximate");
        } else {
            text.append("\nRider has not shared a position yet.");
        }
        trackingText.setText(text.toString());
        mapController.setTrip(payload);
    }

    private void LinearLine(JSONObject event) {
        LinearLayout card = Ui.card(this);
        card.addView(Ui.text(this, Json.title(Json.str(event, "to_status", "status")), 14, true,
                getResources().getColor(com.balajibiryani.core.R.color.bb_orange_dark)));
        Ui.addPair(this, card, "When", Json.str(event, "created_at"));
        Ui.addPair(this, card, "Note", Json.str(event, "note"));
        root.addView(card);
    }

    private void action(String label, String endpoint) {
        Button b = Ui.button(this, label, true);
        b.setOnClickListener(v -> runApi(() -> ApiClient.get(this).post(
                endpoint.replace("{id}", extra("id")), new JSONObject()),
                result -> { toast("Order updated."); load(); }, null));
        root.addView(b);
    }

    @Override protected void onStart() { super.onStart(); if (mapController != null) mapController.onStart(); }
    @Override protected void onResume() {
        super.onResume();
        if (mapController != null) mapController.onResume();
        if (tracker != null) tracker.start();
    }
    @Override protected void onPause() {
        if (tracker != null) tracker.stop();
        if (mapController != null) mapController.onPause();
        super.onPause();
    }
    @Override protected void onStop() { if (mapController != null) mapController.onStop(); super.onStop(); }
    @Override protected void onDestroy() {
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
