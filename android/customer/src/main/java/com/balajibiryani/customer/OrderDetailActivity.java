package com.balajibiryani.customer;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Order status, events, tracking and post-delivery actions. */
public final class OrderDetailActivity extends ApiActivity {
    private static final int FORM = 21;
    private JSONObject order = new JSONObject();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Order" : extra("title"), "Status, events and tracking");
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

        String snapshot = Json.str(order, "address_snapshot");
        if (!snapshot.isEmpty()) {
            LinearLayout address = Ui.card(this);
            Ui.addPair(this, address, "Delivery address", snapshot);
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
            String lat = Json.str(delivery, "latitude", "lat", "current_lat");
            String lng = Json.str(delivery, "longitude", "lng", "current_lng");
            if (!lat.isEmpty() && !lng.isEmpty()) {
                Button maps = Ui.button(this, "Open live location", false);
                maps.setOnClickListener(v -> {
                    try {
                        startActivity(new Intent(Intent.ACTION_VIEW,
                                Uri.parse("geo:" + lat + "," + lng + "?q=" + lat + "," + lng)));
                    } catch (Exception e) {
                        toast("No maps app is installed.");
                    }
                });
                root.addView(maps);
            }
        }

        Ui.section(this, root, "Actions");
        if ("ASSIGNED".equals(status) || "PICKED_UP".equals(status)
                || (delivery != null && ("ASSIGNED".equals(Json.str(delivery, "status"))
                || "PICKED_UP".equals(Json.str(delivery, "status"))))) {
            Button chat = Ui.button(this, "Chat with delivery partner", true);
            chat.setOnClickListener(v -> start(ChatActivity.class, "id", extra("id")));
            root.addView(chat);
        }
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
