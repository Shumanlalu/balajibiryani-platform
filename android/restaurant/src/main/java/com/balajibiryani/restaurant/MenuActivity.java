package com.balajibiryani.restaurant;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Categories and items CRUD plus availability / sold-out control. */
public final class MenuActivity extends ApiActivity {
    private static final int FORM = 51;
    private LinearBox categories;
    private LinearBox items;

    /** Tiny holder so both lists share the same style without an extra XML file. */
    private static final class LinearBox {
        final LinearLayout view;
        LinearBox(LinearLayout view) { this.view = view; }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(getString(R.string.nav_menu), "Categories, items and availability");
        Button addCategory = Ui.button(this, "Add category", true);
        addCategory.setOnClickListener(v -> openForm("category", "New category", "/restaurant/mine/categories", null));
        Button addItem = Ui.button(this, "Add item", true);
        addItem.setOnClickListener(v -> openForm("item", "New item", "/restaurant/mine/items", null));
        root.addView(addCategory);
        root.addView(addItem);
        Ui.section(this, root, "Categories");
        categories = new LinearBox(new LinearLayout(this));
        categories.view.setOrientation(LinearLayout.VERTICAL);
        root.addView(categories.view);
        Ui.section(this, root, "Items");
        items = new LinearBox(new LinearLayout(this));
        items.view.setOrientation(LinearLayout.VERTICAL);
        root.addView(items.view);
        load();
    }

    private void load() {
        runApi(() -> new Object[]{
                        ApiClient.get(this).get("/restaurant/mine/categories"),
                        ApiClient.get(this).get("/restaurant/mine/items")},
                parts -> {
                    renderCategories(Json.array(parts[0]));
                    renderItems(Json.array(parts[1]));
                }, this::load);
    }

    private void renderCategories(JSONArray data) {
        categories.view.removeAllViews();
        for (JSONObject c : Json.objects(data)) {
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.str(c, "name"), 16, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Active", Json.bool(c, "is_active") ? "Yes" : "No");
            Button edit = Ui.button(this, "Edit", false);
            edit.setOnClickListener(v -> openForm("category", "Edit category",
                    "/restaurant/mine/categories/{id}", c));
            Button delete = Ui.button(this, "Delete", false);
            delete.setOnClickListener(v -> confirmDelete("/restaurant/mine/categories/", Json.str(c, "id")));
            LinearLayout row = new LinearLayout(this);
            row.addView(edit);
            row.addView(delete);
            card.addView(row);
            categories.view.addView(card);
        }
        if (categories.view.getChildCount() == 0) {
            categories.view.addView(Ui.text(this, "No categories yet.", 14, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
    }

    private void renderItems(JSONArray data) {
        items.view.removeAllViews();
        for (JSONObject item : Json.objects(data)) {
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.str(item, "name"), 16, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Price", Json.money(item, "price_cents"));
            Ui.addPair(this, card, "Available", Json.bool(item, "is_available") ? "Yes" : "Sold out");
            Ui.addPair(this, card, "Stock", Json.str(item, "stock_qty"));
            Button availability = Ui.button(this, Json.bool(item, "is_available") ? "Mark sold out" : "Mark available", false);
            availability.setOnClickListener(v -> setAvailability(item, !Json.bool(item, "is_available")));
            Button custom = Ui.button(this, "Options", false);
            custom.setOnClickListener(v -> start(CustomizationActivity.class, "item", item.toString()));
            Button edit = Ui.button(this, "Edit", false);
            edit.setOnClickListener(v -> openForm("item", "Edit item", "/restaurant/mine/items/{id}", item));
            Button delete = Ui.button(this, "Delete", false);
            delete.setOnClickListener(v -> confirmDelete("/restaurant/mine/items/", Json.str(item, "id")));
            LinearLayout row = new LinearLayout(this);
            row.addView(availability);
            row.addView(custom);
            row.addView(edit);
            row.addView(delete);
            card.addView(row);
            items.view.addView(card);
        }
        if (items.view.getChildCount() == 0) {
            items.view.addView(Ui.text(this, "No items yet. Add your first dish above.", 14, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
    }

    private void setAvailability(JSONObject item, boolean value) {
        try {
            JSONObject body = new JSONObject();
            body.put("is_available", value);
            body.put("available", value);
            runApi(() -> ApiClient.get(this).post("/restaurant/mine/items/" + Json.str(item, "id")
                    + "/availability", body), result -> load(), null);
        } catch (Exception e) {
            showFriendlyError(com.balajibiryani.core.AppError.friendly("Could not change availability."), null);
        }
    }

    private void openForm(String preset, String title, String endpoint, JSONObject item) {
        Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
        i.putExtra("fieldsPreset", preset);
        i.putExtra("title", title);
        i.putExtra("endpoint", endpoint);
        i.putExtra("method", item == null ? "POST" : "PATCH");
        i.putExtra("id", Json.str(item, "id"));
        i.putExtra("item", item == null ? "{}" : item.toString());
        startActivityForResult(i, FORM);
    }

    private void confirmDelete(String path, String id) {
        new AlertDialog.Builder(this).setTitle("Delete")
                .setMessage("Remove this from your menu? This cannot be undone.")
                .setPositiveButton("Delete", (d, w) -> runApi(() -> ApiClient.get(this).delete(path + id),
                        result -> load(), () -> confirmDelete(path, id)))
                .setNegativeButton("Cancel", null).show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FORM && resultCode == RESULT_OK) load();
    }
}
