package com.balajibiryani.customer;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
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

import org.json.JSONArray;
import org.json.JSONObject;

import org.maplibre.android.maps.MapView;

/** Order status, events, tracking and post-delivery actions. */
public final class OrderDetailActivity extends ApiActivity {
    private static final int FORM = 21;
    private JSONObject order = new JSONObject();
    private JSONObject latestTracking = new JSONObject();
    private MapView mapView;
    private MapController mapController;
    private LinearLayout mapCard;
    private TextView trackingText;
    private Button openLocationBtn;
    private TripTracker tracker;
    private double liveLatitude = Double.NaN;
    private double liveLongitude = Double.NaN;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Order" : extra("title"), "Status, events and tracking");
        mapCard = Ui.card(this);
        trackingText = Ui.text(this, "Live tracking is not available yet.", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        mapCard.addView(trackingText);
        mapView = new MapView(this);
        mapView.setLayoutParams(new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                Ui.dp(this, 250)));
        mapCard.addView(mapView);
        openLocationBtn = Ui.button(this, "Open live location in maps app", false);
        openLocationBtn.setVisibility(View.GONE);
        openLocationBtn.setOnClickListener(v -> {
            if (!MapGeoJson.valid(liveLatitude, liveLongitude)) return;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("geo:" + liveLatitude + ","
                        + liveLongitude + "?q=" + liveLatitude + "," + liveLongitude)));
            } catch (Exception e) {
                toast("No maps app is installed.");
            }
        });
        mapCard.addView(openLocationBtn);
        mapView.onCreate(savedInstanceState);
        mapController = new MapController(this, mapView);
        tracker = new TripTracker(this, "/orders/" + extra("id") + "/tracking", new TripTracker.Listener() {
            @Override public void onUpdate(JSONObject payload) {
                latestTracking = payload;
                renderTracking(payload);
            }
            @Override public void onError(AppError error) {
                trackingText.setText("Live tracking is unavailable right now. Use Refresh to try again.");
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
                },
                this::load);
    }

    private void render(Object eventsPayload) {
        root.removeAllViews();
        String status = Json.str(order, "status");
        sub("Status: " + Json.title(status));
        LinearLayout summary = Ui.card(this);
        Ui.addPair(this, summary, "Order", Json.str(order, "public_id", "id"));
        Ui.addPair(this, summary, "Placed", Json.str(order, "created_at"));
        Ui.addPair(this, summary, "Status", Json.title(status));
        Ui.addPair(this, summary, "Payment", Json.str(order, "payment_method") + " / "
                + Json.title(Json.str(order, "payment_status")));
        Ui.addPair(this, summary, "Total", Json.money(order, "total_cents"));
        root.addView(summary);

        JSONObject snapshot = order.optJSONObject("address_snapshot_json");
        if (snapshot == null || snapshot.length() == 0) snapshot = order.optJSONObject("address_snapshot");
        String snapshotText = formatAddress(snapshot);
        if (!snapshotText.isEmpty()) {
            LinearLayout address = Ui.card(this);
            Ui.addPair(this, address, "Delivery address", snapshotText);
            root.addView(address);
        }

        Ui.section(this, root, "Items");
        for (JSONObject item : Json.objects(order.opt("items"))) {
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.str(item, "name_snapshot", "name"), 15, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Quantity", Json.str(item, "quantity"));
            Ui.addPair(this, card, "Unit price", Json.money(item, "unit_price_cents"));
            root.addView(card);
        }
        if (Json.objects(order.opt("items")).isEmpty()) {
            root.addView(Ui.text(this, "Item details are on their way.", 14, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }

        Ui.section(this, root, "Status timeline");
        for (JSONObject event : Json.objects(eventsPayload)) {
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.title(Json.str(event, "to_status", "status")), 14, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_orange_dark)));
            Ui.addPair(this, card, "When", Json.str(event, "created_at"));
            Ui.addPair(this, card, "Note", Json.str(event, "note"));
            root.addView(card);
        }

        JSONObject delivery = order.optJSONObject("delivery");
        if (delivery != null) {
            Ui.section(this, root, "Delivery");
            LinearLayout card = Ui.card(this);
            Ui.addPair(this, card, "Partner", Json.str(delivery, "partner_name", "partner_id"));
            Ui.addPair(this, card, "Status", Json.title(Json.str(delivery, "status")));
            root.addView(card);
        }

        Ui.section(this, root, "Live tracking");
        renderTracking(latestTracking);
        root.addView(mapCard);

        Ui.section(this, root, "Actions");
        if ("ASSIGNED".equals(status) || "PICKED_UP".equals(status)
                || (delivery != null && ("ASSIGNED".equals(Json.str(delivery, "status"))
                || "PICKED_UP".equals(Json.str(delivery, "status"))))) {
            Button chat = Ui.button(this, "Chat with delivery partner", true);
            chat.setOnClickListener(v -> start(ChatActivity.class, "id", extra("id")));
            root.addView(chat);
            Button call = Ui.button(this, "Call delivery partner", false);
            call.setOnClickListener(v -> openOrderContacts(extra("id")));
            root.addView(call);
        }
        Button callRestaurant = Ui.button(this, "Call restaurant", false);
        callRestaurant.setOnClickListener(v -> openOrderContacts(extra("id")));
        root.addView(callRestaurant);
        if (status.equals("PENDING_APPROVAL") || status.equals("APPROVED") || status.equals("PREPARING")) {
            Button cancel = Ui.button(this, "Cancel order", false);
            cancel.setOnClickListener(v -> openForm("cancel_reason", "Cancel order", "/orders/{id}/cancel", "POST"));
            root.addView(cancel);
        }
        if ("DELIVERED".equals(status)) {
            Button review = Ui.button(this, "Write a review", true);
            review.setOnClickListener(v -> openForm("review_new", "Review order", "/orders/{id}/review", "POST"));
            root.addView(review);
        }
        Button report = Ui.button(this, "Report a problem", false);
        report.setOnClickListener(v -> openForm("report_new", "Report issue", "/orders/{id}/report", "POST"));
        root.addView(report);
        Button reorder = Ui.button(this, "Reorder items", false);
        reorder.setOnClickListener(v -> reorder());
        root.addView(reorder);
        Button refresh = Ui.button(this, "Refresh", false);
        refresh.setOnClickListener(v -> load());
        root.addView(refresh);
    }

    private static String formatAddress(JSONObject snapshot) {
        if (snapshot == null) return "";
        String formatted = Json.str(snapshot, "formatted_address");
        if (!formatted.isEmpty()) return formatted;
        String composed = "";
        for (String key : new String[]{"full_name", "house", "street", "area", "landmark", "city",
                "district", "state", "pincode", "line1", "line2"}) {
            String value = Json.str(snapshot, key);
            if (!value.isEmpty()) composed += (composed.isEmpty() ? "" : ", ") + value;
        }
        return composed.trim();
    }

    private void renderTracking(JSONObject payload) {
        if (mapController == null || trackingText == null) return;
        if (payload == null || payload.length() == 0) {
            trackingText.setText("Waiting for the assigned delivery partner to share a position.");
            openLocationBtn.setVisibility(View.GONE);
            mapController.clear();
            return;
        }
        JSONObject location = payload.optJSONObject("location");
        double lat = MapGeoJson.lat(location);
        double lng = MapGeoJson.lng(location);
        boolean available = location != null && Json.bool(location, "available")
                && MapGeoJson.valid(lat, lng);
        StringBuilder text = new StringBuilder();
        text.append("Status: ").append(Json.title(Json.str(payload, "status")));
        String eta = Json.str(payload, "eta_minutes");
        if (!eta.isEmpty()) {
            text.append(" · ETA ").append(eta).append(" min (")
                    .append(Json.str(payload, "eta_basis", "unavailable")).append(")");
        }
        if (available) {
            liveLatitude = lat;
            liveLongitude = lng;
            text.append("\nPartner: ").append(Json.str(location, "partner_name"))
                    .append(" · ").append(Json.bool(location, "is_stale") ? "Stale" : "Live")
                    .append(" · recorded ").append(Json.str(location, "recorded_at", "unknown"));
            openLocationBtn.setVisibility(View.VISIBLE);
        } else {
            liveLatitude = Double.NaN;
            liveLongitude = Double.NaN;
            text.append("\nNo partner position shared yet.");
            openLocationBtn.setVisibility(View.GONE);
        }
        trackingText.setText(text.toString());
        mapController.setTrip(payload);
    }

    private void openForm(String preset, String title, String endpoint, String method) {
        Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
        i.putExtra("fieldsPreset", preset);
        i.putExtra("title", title);
        i.putExtra("endpoint", endpoint);
        i.putExtra("method", method);
        i.putExtra("id", extra("id"));
        i.putExtra("successMessage", "Thanks, we have recorded that.");
        startActivityForResult(i, FORM);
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

    private void reorder() {
        JSONArray lines = order.optJSONArray("items");
        if (lines == null || lines.length() == 0) {
            toast("There are no items to reorder.");
            return;
        }
        runApi(() -> {
            for (int i = 0; i < lines.length(); i++) {
                JSONObject line = lines.optJSONObject(i);
                if (line == null) continue;
                JSONObject body = new JSONObject();
                try {
                    body.put("item_id", line.opt("item_id"));
                    body.put("quantity", Json.integer(line, "quantity"));
                } catch (Exception ignored) {}
                // Option snapshots are names/prices, not current option ids; the cart is rebuilt from live items.
                ApiClient.get(this).post("/cart/items", body);
            }
            return true;
        }, result -> {
            toast("Items added to your cart.");
            start(CartActivity.class);
        }, null);
    }
}
