package com.balajibiryani.customer;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.ArrayAdapter;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Cart with server-side quote, coupon validation, address choice and idempotent order creation. */
public final class CartActivity extends ApiActivity {
    private static final int ADDRESS_REQUEST = 7;
    private LinearLayout itemsBox;
    private LinearLayout breakdownBox;
    private Spinner addressSpinner;
    private Spinner paymentSpinner;
    private EditText couponField;
    private EditText noteField;
    private JSONObject cart = new JSONObject();
    private JSONArray cartItems = new JSONArray();
    private JSONArray addresses = new JSONArray();
    private JSONObject quote = new JSONObject();
    private String couponCode = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Your cart", "Transparent pricing - no surprises");
        itemsBox = new LinearLayout(this);
        itemsBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(itemsBox);

        Ui.section(this, root, "Delivery address");
        addressSpinner = new Spinner(this);
        root.addView(addressSpinner);
        Button newAddress = Ui.button(this, "Add a new address", false);
        newAddress.setOnClickListener(v -> startForResult(CustomerAddressActivity.class, ADDRESS_REQUEST,
                "mode", "pick"));
        root.addView(newAddress);

        Ui.section(this, root, "Coupon");
        couponField = Ui.edit(this, "Coupon code", "", false, false);
        root.addView(couponField);
        Button validateCoupon = Ui.button(this, "Validate coupon", false);
        validateCoupon.setOnClickListener(v -> validateCoupon());
        root.addView(validateCoupon);

        Ui.section(this, root, "Payment");
        paymentSpinner = new Spinner(this);
        paymentSpinner.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"COD", "MANUAL"}));
        root.addView(paymentSpinner);
        root.addView(Ui.text(this, "COD = pay on delivery. MANUAL = pay via the instructions shown after ordering.",
                13, false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));

        root.addView(Ui.label(this, "Note for the restaurant (optional)"));
        noteField = Ui.edit(this, "Note", "", false, true);
        root.addView(noteField);

        Ui.section(this, root, "Price breakdown (from server)");
        breakdownBox = new LinearLayout(this);
        breakdownBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(breakdownBox);
        Button refreshQuote = Ui.button(this, "Refresh quote", false);
        refreshQuote.setOnClickListener(v -> refreshQuote());
        root.addView(refreshQuote);
        Button place = Ui.button(this, "Place order", true);
        place.setOnClickListener(v -> placeOrder());
        root.addView(place);
        load();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == ADDRESS_REQUEST && resultCode == RESULT_OK && data != null) {
            load();
        }
    }

    private void load() {
        runApi(() -> new Object[]{
                        ApiClient.get(this).get("/cart"),
                        ApiClient.get(this).get("/addresses")},
                parts -> {
                    cart = Json.object(parts[0]);
                    cartItems = cart.optJSONArray("items") != null ? cart.optJSONArray("items") : Json.array(parts[0]);
                    addresses = Json.array(parts[1]);
                    renderItems();
                    renderAddresses();
                    refreshQuote();
                },
                this::load);
    }

    private void renderItems() {
        itemsBox.removeAllViews();
        for (JSONObject item : Json.objects(cartItems)) {
            LinearLayout card = Ui.card(this);
            String name = Json.str(item, "name_snapshot", "item_name", "name");
            if (name.isEmpty()) name = "Item #" + Json.str(item, "item_id");
            card.addView(Ui.text(this, name, 15, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Quantity", Json.str(item, "quantity", "qty"));
            Ui.addPair(this, card, "Unit price", Json.money(item, "unit_price_cents", "price_cents"));
            itemsBox.addView(card);
        }
        if (itemsBox.getChildCount() == 0) {
            itemsBox.addView(Ui.text(this, "Your cart is empty. Add something delicious first.", 15, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
    }

    private void renderAddresses() {
        String[] labels = new String[addresses.length()];
        for (int i = 0; i < addresses.length(); i++) {
            JSONObject a = addresses.optJSONObject(i);
            labels[i] = Json.str(a, "label", "line1") + " - " + Json.str(a, "line1") + ", " + Json.str(a, "city");
        }
        addressSpinner.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                labels.length == 0 ? new String[]{"No saved address"} : labels));
    }

    private JSONObject address() {
        int pos = addressSpinner.getSelectedItemPosition();
        if (pos < 0 || pos >= addresses.length()) return new JSONObject();
        return addresses.optJSONObject(pos);
    }

    private int cartRestaurantId() {
        int id = Json.integer(cart, "restaurant_id");
        if (id == 0 && !Json.objects(cartItems).isEmpty()) {
            id = Json.integer(Json.objects(cartItems).get(0), "restaurant_id");
        }
        return id;
    }

    private JSONArray optionIds(JSONObject item) {
        JSONArray out = new JSONArray();
        for (JSONObject option : Json.objects(item.opt("options_json"))) {
            int id = Json.integer(option, "id");
            if (id > 0) out.put(id);
        }
        return out;
    }

    private JSONArray quoteItems() {
        JSONArray out = new JSONArray();
        for (JSONObject item : Json.objects(cartItems)) {
            JSONObject line = new JSONObject();
            try {
                line.put("item_id", Json.integer(item, "item_id"));
                line.put("quantity", Json.integer(item, "quantity", "qty"));
                line.put("options", optionIds(item));
            } catch (Exception ignored) {}
            out.put(line);
        }
        return out;
    }

    private void validateCoupon() {
        String code = couponField.getText().toString().trim();
        if (code.isEmpty()) {
            toast("Enter a coupon code first.");
            return;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("code", code);
            body.put("restaurant_id", cartRestaurantId());
            long subtotal = 0;
            for (JSONObject item : Json.objects(cartItems)) {
                subtotal += Json.longValue(item.opt("unit_price_cents")) * Json.integer(item, "quantity", "qty");
            }
            body.put("subtotal_cents", subtotal);
            runApi(() -> ApiClient.get(this).post("/coupons/validate", body), result -> {
                JSONObject r = Json.object(result);
                if (Json.bool(r, "valid")) {
                    couponCode = code;
                    toast("Coupon accepted. Saving " + Json.money(r, "discount_cents") + ".");
                    refreshQuote();
                } else {
                    showFriendlyError(AppError.friendly(Json.str(r, "reason", "That coupon did not work.")), null);
                }
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not check that coupon."), null);
        }
    }

    private void refreshQuote() {
        try {
            JSONObject body = new JSONObject();
            JSONObject addr = address();
            body.put("address_id", Json.str(addr, "id"));
            if (!couponCode.isEmpty()) body.put("coupon_code", couponCode);
            body.put("restaurant_id", cartRestaurantId());
            body.put("items", quoteItems());
            runApi(() -> ApiClient.get(this).post("/orders/quote", body), result -> {
                quote = Json.object(result);
                renderQuote();
            }, this::refreshQuote);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not calculate the bill."), null);
        }
    }

    private void renderQuote() {
        breakdownBox.removeAllViews();
        String[][] rows = {
                {"Subtotal", "subtotal_cents"},
                {"Discount", "discount_cents"},
                {"Delivery fee", "delivery_fee_cents"},
                {"Service fee", "service_fee_cents"},
                {"Tax", "tax_cents"},
                {"Total", "total_cents"}
        };
        for (String[] row : rows) {
            String value = Json.str(quote, row[1]);
            Ui.addPair(this, breakdownBox, row[0], value.isEmpty() ? "-" : Json.money(value));
        }
        String policy = Json.str(quote, "policy_snapshot");
        if (!policy.isEmpty()) {
            breakdownBox.addView(Ui.text(this, "Policy: " + policy, 12, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
    }

    private void placeOrder() {
        JSONObject addr = address();
        if (Json.str(addr, "id").isEmpty()) {
            showFriendlyError(AppError.friendly("Please add or select a delivery address."), null);
            return;
        }
        if (quote.length() == 0) {
            showFriendlyError(AppError.friendly("Please wait for the price breakdown before ordering."), null);
            return;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("address_id", Json.str(addr, "id"));
            body.put("payment_method", String.valueOf(paymentSpinner.getSelectedItem()));
            if (!couponCode.isEmpty()) body.put("coupon_code", couponCode);
            String note = noteField.getText().toString().trim();
            if (!note.isEmpty()) body.put("note", note);
            final JSONObject payload = body;
            final String key = idempotencyKey();
            runApi(() -> ApiClient.get(this).post("/orders", payload, key), result -> {
                JSONObject order = Json.object(result);
                toast("Order placed!");
                start(OrderDetailActivity.class, "id", Json.str(order, "id"),
                        "title", "Order #" + Json.str(order, "public_id", "id"), "item", order.toString());
                finish();
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not place the order."), null);
        }
    }
}
