package com.balajibiryani.customer;

import android.app.AlertDialog;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Restaurant menu with server-defined customisation groups and cart editing. */
public final class RestaurantActivity extends ApiActivity {
    private JSONArray menuItems = new JSONArray();
    private JSONArray cartItems = new JSONArray();
    private LinearLayout itemsBox;
    private LinearLayout filterBox;
    private LinearLayout infoCard;
    private String filterCategory = "";
    private boolean resumedOnce;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Restaurant" : extra("title"), "Menu and customisations");
        Button cart = Ui.button(this, "View cart", true);
        cart.setOnClickListener(v -> start(CartActivity.class));
        root.addView(cart);
        filterBox = new LinearLayout(this);
        filterBox.setOrientation(LinearLayout.HORIZONTAL);
        android.widget.HorizontalScrollView fs = new android.widget.HorizontalScrollView(this);
        fs.addView(filterBox);
        root.addView(fs);
        itemsBox = new LinearLayout(this);
        itemsBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(itemsBox);
        load();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (resumedOnce) load();
        resumedOnce = true;
    }

    private void load() {
        String id = extra("id");
        runApi(() -> new Object[]{
                        ApiClient.get(this).get("/restaurants/" + id),
                        ApiClient.get(this).get("/restaurants/" + id + "/menu"),
                        ApiClient.get(this).get("/cart")},
                parts -> {
                    JSONObject restaurant = Json.object(parts[0]);
                    if (restaurant.length() > 0) {
                        if (infoCard == null) {
                            infoCard = Ui.card(this);
                            root.addView(infoCard, 1);
                        }
                        infoCard.removeAllViews();
                        infoCard.addView(Ui.text(this, Json.str(restaurant, "name"), 17, true,
                                getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                        String desc = Json.str(restaurant, "description", "address_line");
                        if (!desc.isEmpty()) infoCard.addView(Ui.text(this, desc, 13, false,
                                getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
                        Ui.addPair(this, infoCard, "City", Json.str(restaurant, "city"));
                        Ui.addPair(this, infoCard, "Prep time", Json.str(restaurant, "prep_time_min") + " min");
                        Ui.addPair(this, infoCard, "Open", Json.bool(restaurant, "is_open") ? "Yes" : "No");
                    }
                    extractMenu(parts[1]);
                    cartItems = Json.array(Json.object(parts[2]).opt("items"));
                    if (Json.array(parts[2]).length() > 0) cartItems = Json.array(parts[2]);
                    buildFilters();
                    renderItems();
                },
                this::load);
    }

    private void extractMenu(Object payload) {
        menuItems = new JSONArray();
        if (payload instanceof JSONArray) {
            JSONArray a = (JSONArray) payload;
            for (int i = 0; i < a.length(); i++) {
                Object o = a.opt(i);
                if (o instanceof JSONObject && ((JSONObject) o).has("items")) {
                    JSONArray inner = ((JSONObject) o).optJSONArray("items");
                    if (inner != null) appendAll(inner, Json.str((JSONObject) o, "id"));
                } else append(o);
            }
            return;
        }
        JSONObject o = Json.object(payload);
        JSONArray items = o.optJSONArray("items");
        if (items != null) appendAll(items, "");
        JSONArray categories = o.optJSONArray("categories");
        if (categories != null) {
            for (int i = 0; i < categories.length(); i++) {
                Object c = categories.opt(i);
                if (c instanceof JSONObject) {
                    JSONArray inner = ((JSONObject) c).optJSONArray("items");
                    if (inner != null) appendAll(inner, Json.str((JSONObject) c, "id"));
                }
            }
        }
    }

    private void append(Object o) {
        if (o instanceof JSONObject) menuItems.put(o);
    }

    private void appendAll(JSONArray a, String categoryId) {
        for (int i = 0; i < a.length(); i++) {
            Object o = a.opt(i);
            if (o instanceof JSONObject) {
                JSONObject item = (JSONObject) o;
                if (!categoryId.isEmpty() && !item.has("category_id")) {
                    try { item.put("category_id", Json.integer(categoryId)); } catch (Exception ignored) {}
                }
                menuItems.put(item);
            }
        }
    }

    private void buildFilters() {
        filterBox.removeAllViews();
        Button all = Ui.button(this, "All items", true);
        all.setOnClickListener(v -> { filterCategory = ""; renderItems(); });
        filterBox.addView(all);
        // Categories are read from the menu itself when the server nests them.
        for (int i = 0; i < menuItems.length(); i++) {
            JSONObject item = menuItems.optJSONObject(i);
            String id = Json.str(item, "category_id");
            String name = Json.str(item, "category_name");
            if (id.isEmpty() || name.isEmpty()) continue;
            boolean exists = false;
            for (int j = 0; j < filterBox.getChildCount(); j++) {
                if (name.equals(((Button) filterBox.getChildAt(j)).getText().toString())) exists = true;
            }
            if (exists) continue;
            final String value = id;
            Button b = Ui.button(this, name, false);
            b.setOnClickListener(v -> { filterCategory = value; renderItems(); });
            filterBox.addView(b);
        }
    }

    private void renderItems() {
        itemsBox.removeAllViews();
        int shown = 0;
        for (int i = 0; i < menuItems.length(); i++) {
            JSONObject item = menuItems.optJSONObject(i);
            if (item == null) continue;
            if (!filterCategory.isEmpty() && !filterCategory.equals(Json.str(item, "category_id"))) continue;
            shown++;
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.str(item, "name"), 16, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            String desc = Json.str(item, "description");
            if (!desc.isEmpty()) card.addView(Ui.text(this, desc, 13, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            Ui.addPair(this, card, "Price", Json.money(item, "price_cents"));
            if (Json.bool(item, "is_vegetarian")) Ui.addPair(this, card, "Type", "Vegetarian");
            if (!Json.bool(item, "is_available", "available", "in_stock")) {
                card.addView(Ui.text(this, "Sold out", 13, true,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_red)));
            } else {
                final JSONObject target = item;
                card.setOnClickListener(v -> customize(target));
            }
            itemsBox.addView(card);
        }
        if (shown == 0) itemsBox.addView(Ui.text(this, "No items in this category.", 15, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
    }

    private JSONObject existingCartItem(String itemId, JSONArray selected) {
        for (JSONObject c : Json.objects(cartItems)) {
            if (!Json.str(c, "item_id").equals(itemId)) continue;
            // A null selection means "any option combination" for this item.
            if (selected == null || sameOptions(c.opt("options_json"), selected)) return c;
        }
        return null;
    }

    private boolean sameOptions(Object raw, JSONArray selected) {
        JSONArray a = raw instanceof JSONArray ? (JSONArray) raw : new JSONArray();
        if (a.length() != selected.length()) return false;
        java.util.List<String> left = new java.util.ArrayList<>();
        for (int i = 0; i < a.length(); i++) {
            Object v = a.opt(i);
            if (v instanceof JSONObject) v = ((JSONObject) v).opt("id");
            left.add(String.valueOf(v));
        }
        java.util.List<String> right = new java.util.ArrayList<>();
        for (int i = 0; i < selected.length(); i++) right.add(String.valueOf(selected.opt(i)));
        java.util.Collections.sort(left);
        java.util.Collections.sort(right);
        return left.equals(right);
    }

    private void customize(JSONObject item) {
        ScrollView scroll = new ScrollView(this);
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(Ui.dp(this, 16), Ui.dp(this, 12), Ui.dp(this, 16), Ui.dp(this, 12));
        form.addView(Ui.text(this, Json.str(item, "name"), 18, true,
                getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
        final java.util.List<CheckBox> boxes = new java.util.ArrayList<>();
        JSONArray groups = item.optJSONArray("customization_groups");
        if (groups == null) groups = new JSONArray();
        for (int g = 0; g < groups.length(); g++) {
            JSONObject group = groups.optJSONObject(g);
            if (group == null) continue;
            form.addView(Ui.label(this, Json.str(group, "name")
                    + (Json.bool(group, "is_required") ? " (required)" : "")));
            JSONArray options = group.optJSONArray("options");
            if (options == null) continue;
            for (int o = 0; o < options.length(); o++) {
                JSONObject option = options.optJSONObject(o);
                if (option == null) continue;
                CheckBox cb = new CheckBox(this);
                cb.setText(Json.str(option, "name") + "  "
                        + (Json.integer(option, "price_cents") > 0
                        ? "+" + Json.money(option, "price_cents") : ""));
                cb.setTag(Json.str(option, "id"));
                cb.setTextColor(getResources().getColor(com.balajibiryani.core.R.color.bb_ink));
                boxes.add(cb);
                form.addView(cb);
            }
        }
        form.addView(Ui.label(this, "Quantity"));
        EditText qty = Ui.edit(this, "Quantity", "1", false, false);
        qty.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        form.addView(qty);
        form.addView(Ui.label(this, "Note for the kitchen (optional)"));
        EditText note = Ui.edit(this, "Note", "", false, true);
        form.addView(note);
        scroll.addView(form);

        final String itemId = Json.str(item, "id");
        JSONObject existing = existingCartItem(itemId, null);
        if (existing != null) {
            qty.setText(Json.str(existing, "quantity", "qty", "1"));
            note.setText(Json.str(existing, "note"));
            JSONArray current = Json.array(existing.opt("options_json"));
            for (CheckBox cb : boxes) {
                for (int i = 0; i < current.length(); i++) {
                    Object value = current.opt(i);
                    if (value instanceof JSONObject) value = ((JSONObject) value).opt("id");
                    if (String.valueOf(cb.getTag()).equals(String.valueOf(value))) cb.setChecked(true);
                }
            }
        }
        AlertDialog dialog = new AlertDialog.Builder(this)
                .setTitle("Add to cart")
                .setView(scroll)
                .setNegativeButton("Cancel", null)
                .create();
        dialog.setButton(AlertDialog.BUTTON_POSITIVE, existing == null ? "Add" : "Update", (d, which) -> {
            JSONArray selected = new JSONArray();
            for (CheckBox cb : boxes) if (cb.isChecked()) selected.put(Json.integer(cb.getTag()));
            int quantity = Json.integer(qty.getText().toString());
            if (quantity < 1) {
                toast("Quantity must be at least 1.");
                return;
            }
            d.dismiss();
            saveCartItem(itemId, existing, quantity, selected, note.getText().toString().trim());
        });
        if (existing != null) {
            dialog.setButton(AlertDialog.BUTTON_NEUTRAL, "Remove", (d, which) -> {
                d.dismiss();
                deleteCartItem(Json.str(existing, "cart_item_id"));
            });
        }
        dialog.show();
    }

    private void saveCartItem(String itemId, JSONObject existing, int quantity, JSONArray options, String note) {
        try {
            JSONObject body = new JSONObject();
            body.put("item_id", Json.integer(itemId));
            if (!itemId.matches("\\d+")) body.put("item_id", itemId);
            body.put("quantity", quantity);
            body.put("options", options);
            body.put("note", note);
            final JSONObject payload = body;
            final String path = existing == null ? "/cart/items" : "/cart/items/" + Json.str(existing, "cart_item_id");
            runApi(() -> existing == null ? ApiClient.get(this).post(path, payload)
                            : ApiClient.get(this).patch(path, payload),
                    result -> { toast(existing == null ? "Added to cart." : "Cart updated."); load(); },
                    () -> saveCartItem(itemId, existing, quantity, options, note));
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not update the cart."), null);
        }
    }

    private void deleteCartItem(String id) {
        runApi(() -> ApiClient.get(this).delete("/cart/items/" + id),
                result -> { toast("Removed from cart."); load(); },
                () -> deleteCartItem(id));
    }
}
