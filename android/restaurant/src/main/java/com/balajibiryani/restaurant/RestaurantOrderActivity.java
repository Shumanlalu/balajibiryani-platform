package com.balajibiryani.restaurant;

import android.content.Intent;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

/** Kitchen order detail with accept / prepare / ready transitions. */
public final class RestaurantOrderActivity extends ApiActivity {
    private JSONObject order = new JSONObject();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Order" : extra("title"), "Kitchen actions");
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
        Button refresh = Ui.button(this, "Refresh", false);
        refresh.setOnClickListener(v -> load());
        root.addView(refresh);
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
}
