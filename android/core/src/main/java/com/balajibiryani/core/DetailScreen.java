package com.balajibiryani.core;

import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

/** Generic read-only detail renderer with up to three simple backend actions. */
public class DetailScreen extends ApiActivity {
    private JSONObject data = new JSONObject();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        String title = extra("title");
        screen(title.isEmpty() ? "Details" : title, extra("subtitle"));
        load();
    }

    protected String endpoint() {
        return extra("endpoint").replace("{id}", extra("id"));
    }

    protected void load() {
        runApi(() -> ApiClient.get(this).get(endpoint()), this::render, this::load);
    }

    protected void render(Object payload) {
        data = Json.object(payload);
        root.removeAllViews();
        if (data.length() == 0) {
            root.addView(Ui.text(this, "No details available yet.", 15, false,
                    getResources().getColor(R.color.bb_muted)));
            return;
        }
        renderObject(data, null);
        addActions();
        Button refresh = Ui.button(this, "Refresh", false);
        refresh.setOnClickListener(v -> load());
        root.addView(refresh);
    }

    private void renderObject(JSONObject o, String heading) {
        if (heading != null) Ui.section(this, root, heading);
        LinearLayout card = Ui.card(this);
        java.util.Iterator<String> keys = o.keys();
        while (keys.hasNext()) {
            String key = keys.next();
            Object value = o.opt(key);
            if (value == null || value == JSONObject.NULL) continue;
            if (value instanceof JSONObject) {
                root.addView(card);
                renderObject((JSONObject) value, Json.title(key));
                card = Ui.card(this);
            } else if (value instanceof JSONArray) {
                root.addView(card);
                renderArray(key, (JSONArray) value);
                card = Ui.card(this);
            } else {
                String text = String.valueOf(value);
                if (key.toLowerCase().contains("cents")) text = Json.money(text);
                Ui.addPair(this, card, Json.title(key), text);
            }
        }
        if (card.getChildCount() > 0) root.addView(card);
    }

    private void renderArray(String key, JSONArray array) {
        Ui.section(this, root, Json.title(key));
        for (int i = 0; i < array.length(); i++) {
            Object v = array.opt(i);
            LinearLayout card = Ui.card(this);
            if (v instanceof JSONObject) {
                JSONObject o = (JSONObject) v;
                String name = Json.str(o, "name", "title", "subject", "message", "status");
                Ui.addPair(this, card, name.isEmpty() ? "Entry " + (i + 1) : name,
                        Json.str(o, "body", "description", "note", "status", "created_at"));
            } else {
                Ui.addPair(this, card, "Entry " + (i + 1), String.valueOf(v));
            }
            root.addView(card);
        }
        if (array.length() == 0) {
            root.addView(Ui.text(this, "Nothing here yet.", 14, false,
                    getResources().getColor(R.color.bb_muted)));
        }
    }

    private void addActions() {
        for (int n = 1; n <= 3; n++) {
            String label = extra("action" + n + "Label");
            String endpoint = extra("action" + n + "Endpoint");
            if (label.isEmpty() || endpoint.isEmpty()) continue;
            Button b = Ui.button(this, label, n == 1);
            final int idx = n;
            b.setOnClickListener(v -> {
                JSONObject body = jsonExtra("action" + idx + "Body");
                String method = extra("action" + idx + "Method");
                runApi(() -> {
                    String path = endpoint.replace("{id}", extra("id"));
                    if ("PATCH".equalsIgnoreCase(method)) return ApiClient.get(this).patch(path, body);
                    return ApiClient.get(this).post(path, body);
                }, result -> load(), null);
            });
            root.addView(b);
        }
    }

    protected JSONObject current() { return data; }
}
