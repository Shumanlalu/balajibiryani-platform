package com.balajibiryani.customer;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

/** Saved addresses, with add/edit/delete and a pick mode used by checkout. */
public final class CustomerAddressActivity extends ApiActivity {
    private static final int FORM = 12;
    private LinearLayout listBox;
    private boolean pickMode;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        pickMode = "pick".equals(extra("mode"));
        screen(pickMode ? "Choose address" : "Saved addresses", "Deliver to the right doorstep");
        Button add = Ui.button(this, "Add address", true);
        add.setOnClickListener(v -> openForm(null));
        root.addView(add);
        listBox = new LinearLayout(this);
        listBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(listBox);
        load();
    }

    private void load() {
        runApi(() -> ApiClient.get(this).get("/addresses"), data -> {
            listBox.removeAllViews();
            for (JSONObject a : Json.objects(data)) {
                LinearLayout card = Ui.card(this);
                card.addView(Ui.text(this, Json.str(a, "label", "line1"), 16, true,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                card.addView(Ui.text(this, Json.str(a, "line1", "line2", "landmark"), 14, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                card.addView(Ui.text(this, Json.str(a, "city") + " " + Json.str(a, "pincode"), 13, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
                String instructions = Json.str(a, "instructions");
                if (!instructions.isEmpty()) Ui.addPair(this, card, "Instructions", instructions);
                double lat = com.balajibiryani.core.MapGeoJson.number(a.opt("latitude"));
                double lng = com.balajibiryani.core.MapGeoJson.number(a.opt("longitude"));
                if (com.balajibiryani.core.MapGeoJson.valid(lat, lng)) {
                    Ui.addPair(this, card, "Map pin", String.format(java.util.Locale.US, "%.6f, %.6f", lat, lng));
                }
                if (pickMode) {
                    card.setOnClickListener(v -> {
                        Intent out = new Intent();
                        out.putExtra("item", a.toString());
                        setResult(RESULT_OK, out);
                        finish();
                    });
                } else {
                    Button edit = Ui.button(this, "Edit", false);
                    edit.setOnClickListener(v -> openForm(a));
                    Button delete = Ui.button(this, "Delete", false);
                    delete.setOnClickListener(v -> confirmDelete(a));
                    LinearLayout row = new LinearLayout(this);
                    row.addView(edit);
                    row.addView(delete);
                    card.addView(row);
                }
                listBox.addView(card);
            }
            if (listBox.getChildCount() == 0) {
                listBox.addView(Ui.text(this, "No addresses saved yet.", 15, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            }
        }, this::load);
    }

    private void openForm(JSONObject address) {
        // AddressMapActivity handles both map-assisted and fully manual entry.
        Intent i = new Intent(this, AddressMapActivity.class);
        i.putExtra("title", address == null ? "New address" : "Edit address");
        i.putExtra("id", Json.str(address, "id"));
        i.putExtra("item", address == null ? "{}" : address.toString());
        if (pickMode) i.putExtra("mode", "pick");
        startActivityForResult(i, FORM);
    }

    private void confirmDelete(JSONObject address) {
        final String id = Json.str(address, "id");
        new AlertDialog.Builder(this).setTitle("Delete address")
                .setMessage("Remove this address? Orders already placed keep their own snapshot.")
                .setPositiveButton("Delete", (d, w) -> runApi(() -> ApiClient.get(this).delete("/addresses/" + id),
                        result -> load(), () -> confirmDelete(address)))
                .setNegativeButton("Cancel", null).show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != FORM || resultCode != RESULT_OK) return;
        String savedItem = data == null ? "" : data.getStringExtra("item");
        if (pickMode && savedItem != null && !savedItem.isEmpty()) {
            Intent out = new Intent();
            out.putExtra("item", savedItem);
            setResult(RESULT_OK, out);
            finish();
            return;
        }
        load();
    }
}
