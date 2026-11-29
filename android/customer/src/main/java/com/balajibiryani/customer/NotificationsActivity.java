package com.balajibiryani.customer;

import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** In-app notifications with mark-as-read. */
public final class NotificationsActivity extends ApiActivity {
    private LinearLayout listBox;
    private JSONArray items = new JSONArray();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(getString(R.string.nav_notifications), "Updates from your orders");
        Button markAll = Ui.button(this, "Mark all as read", true);
        markAll.setOnClickListener(v -> markRead(new JSONArray()));
        root.addView(markAll);
        listBox = new LinearLayout(this);
        listBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(listBox);
        load();
    }

    private void load() {
        runApi(() -> ApiClient.get(this).get("/notifications?limit=50"), data -> {
            items = Json.array(data);
            listBox.removeAllViews();
            for (JSONObject n : Json.objects(items)) {
                LinearLayout card = Ui.card(this);
                card.addView(Ui.text(this, Json.str(n, "title"), 15, true,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                card.addView(Ui.text(this, Json.str(n, "body", "message"), 14, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                Ui.addPair(this, card, "Received", Json.str(n, "created_at"));
                if (!Json.bool(n, "is_read")) {
                    card.setOnClickListener(v -> {
                        JSONArray ids = new JSONArray();
                        ids.put(Json.str(n, "id"));
                        markRead(ids);
                    });
                }
                listBox.addView(card);
            }
            if (listBox.getChildCount() == 0) {
                listBox.addView(Ui.text(this, "All caught up. No notifications yet.", 15, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            }
        }, this::load);
    }

    private void markRead(JSONArray ids) {
        try {
            JSONObject body = new JSONObject();
            if (ids.length() > 0) body.put("ids", ids);
            runApi(() -> ApiClient.get(this).post("/notifications/read", body), result -> load(), null);
        } catch (Exception e) {
            showFriendlyError(com.balajibiryani.core.AppError.friendly("Could not update notifications."), null);
        }
    }
}
