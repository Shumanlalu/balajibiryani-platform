package com.balajibiryani.core;

import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/** Convenience base for data-driven screens. */
public abstract class ApiActivity extends BaseActivity {
    protected LinearLayout root;
    protected TextView screenTitle;
    protected TextView screenSubtitle;
    protected ListView list;
    protected EditText search;
    protected TextView emptyView;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
    }

    protected void screen(String title, String subtitle) {
        setContentView(R.layout.core_screen);
        root = findViewById(R.id.core_content);
        screenTitle = findViewById(R.id.core_screen_title);
        screenSubtitle = findViewById(R.id.core_screen_subtitle);
        screenTitle.setText(title);
        screenSubtitle.setText(subtitle == null ? "" : subtitle);
    }

    protected void listScreen(String title) {
        setContentView(R.layout.core_list_screen);
        screenTitle = findViewById(R.id.core_list_title);
        screenTitle.setText(title);
        list = findViewById(R.id.core_list);
        search = findViewById(R.id.core_list_search);
        emptyView = findViewById(R.id.core_list_empty);
    }

    protected void sub(String text) {
        if (screenSubtitle != null) screenSubtitle.setText(text == null ? "" : text);
    }

    protected String extra(String key) {
        String v = getIntent().getStringExtra(key);
        return v == null ? "" : v;
    }

    protected JSONObject jsonExtra(String key) {
        String s = extra(key);
        if (s.isEmpty()) return new JSONObject();
        try { return new JSONObject(s); } catch (Exception e) { return new JSONObject(); }
    }

    /** Stays stable for the lifetime of this screen so safe retries do not create duplicates. */
    protected String idempotencyKey() {
        String key = extra("idempotency_key");
        return key.isEmpty() ? UUID.randomUUID().toString() : key;
    }

    protected void start(Class<?> activity, String... extras) {
        open(activity, extras);
    }

    protected void startForResult(Class<?> activity, int requestCode, String... extras) {
        Intent i = new Intent(this, activity);
        for (int n = 0; n + 1 < extras.length; n += 2) i.putExtra(extras[n], extras[n + 1]);
        startActivityForResult(i, requestCode);
    }

    /**
     * Opens the order-scoped contact picker. Numbers come from the authenticated
     * backend endpoint and are never embedded in polling/tracking payloads.
     */
    protected void openOrderContacts(String orderId) {
        runApi(() -> ApiClient.get(this).get("/orders/" + orderId + "/contact"), data -> {
            JSONArray contacts = Json.array(Json.object(data).opt("contacts"));
            if (contacts.length() == 0) {
                toast("No contact number is available for this order yet.");
                return;
            }
            final List<String> tels = new ArrayList<>();
            List<String> labels = new ArrayList<>();
            for (int i = 0; i < contacts.length(); i++) {
                JSONObject contact = Json.object(contacts.opt(i));
                String name = Json.str(contact, "name");
                String masked = Json.str(contact, "masked");
                String label = Json.str(contact, "label", "Contact");
                labels.add(label + (name.isEmpty() ? "" : " · " + name)
                        + (masked.isEmpty() ? "" : " · " + masked));
                tels.add(Json.str(contact, "tel"));
            }
            new AlertDialog.Builder(this).setTitle("Call")
                    .setItems(labels.toArray(new String[0]), (dialog, which) -> {
                        if (which < 0 || which >= tels.size()) return;
                        String tel = tels.get(which);
                        if (tel.isEmpty()) return;
                        try {
                            startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse(tel)));
                        } catch (Exception e) {
                            toast("No phone app is installed.");
                        }
                    })
                    .setNegativeButton("Cancel", null).show();
        }, null);
    }
}
