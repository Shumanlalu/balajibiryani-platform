package com.balajibiryani.delivery;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

/** Assignment flow: accept/reject, external maps navigation, pickup, OTP proof and failure. */
public final class AssignmentDetailActivity extends ApiActivity {
    private static final int FORM = 71;
    private JSONObject assignment = new JSONObject();
    private JSONObject order = new JSONObject();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Assignment" : extra("title"), "Pickup, navigate, deliver");
        assignment = jsonExtra("item");
        load();
    }

    private void load() {
        String orderId = Json.str(assignment, "order_id");
        if (Json.str(assignment, "id").isEmpty() && !orderId.isEmpty()) {
            runApi(() -> ApiClient.get(this).get(ApiClient.query("/delivery/assignments",
                    "status", "OFFERED")), data -> {
                for (JSONObject a : Json.objects(data)) {
                    if (orderId.equals(Json.str(a, "order_id"))) { assignment = a; break; }
                }
                render();
            }, this::load);
        } else render();
        if (!orderId.isEmpty()) {
            runQuiet(() -> ApiClient.get(this).get("/orders/" + orderId), data -> {
                order = Json.object(data);
                String deliveryId = Json.str(order, "delivery_id");
                JSONObject delivery = order.optJSONObject("delivery");
                if (deliveryId.isEmpty() && delivery != null) deliveryId = Json.str(delivery, "id");
                if (!deliveryId.isEmpty() && Json.str(assignment, "id").isEmpty()) {
                    try {
                        JSONObject merged = new JSONObject(assignment.toString());
                        merged.put("id", deliveryId);
                        if (delivery != null && Json.str(merged, "status").isEmpty()) {
                            merged.put("status", Json.str(delivery, "status"));
                        }
                        assignment = merged;
                    } catch (Exception ignored) { }
                }
                render();
            });
        }
    }

    private void render() {
        root.removeAllViews();
        String status = Json.str(assignment, "status");
        sub("Assignment " + Json.str(assignment, "id") + " - " + Json.title(status));
        LinearLayout card = Ui.card(this);
        Ui.addPair(this, card, "Order", Json.str(assignment, "order_id", "public_id"));
        Ui.addPair(this, card, "Status", Json.title(status));
        Ui.addPair(this, card, "Assigned", Json.str(assignment, "created_at"));
        if (order.length() > 0) {
            Ui.addPair(this, card, "Collect from", Json.str(order, "restaurant_name", "restaurant_id"));
            Ui.addPair(this, card, "Deliver to", Json.str(order, "address_snapshot"));
            Ui.addPair(this, card, "Order total", Json.money(order, "total_cents"));
        }
        root.addView(card);

        Button navigate = Ui.button(this, "Navigate with maps", true);
        navigate.setOnClickListener(v -> navigate());
        root.addView(navigate);

        Ui.section(this, root, "Delivery steps");
        if ("OFFERED".equals(status)) {
            Button accept = Ui.button(this, "Accept assignment", true);
            accept.setOnClickListener(v -> changeAssignment("/accept", new JSONObject(), true));
            root.addView(accept);
            Button reject = Ui.button(this, "Reject", false);
            reject.setOnClickListener(v -> openForm("reject_assignment", "Reject assignment", "/reject"));
            root.addView(reject);
        } else if ("ACCEPTED".equals(status)) {
            Button pickup = Ui.button(this, "Confirm pickup", true);
            pickup.setOnClickListener(v -> deliveryAction("/pickup", new JSONObject(), "PICKED_UP"));
            root.addView(pickup);
            Button fail = Ui.button(this, "Failed delivery attempt", false);
            fail.setOnClickListener(v -> openForm("failure_reason", "Failed attempt", "/fail"));
            root.addView(fail);
        } else if ("PICKED_UP".equals(status) || "ASSIGNED".equals(status)) {
            Button delivered = Ui.button(this, "Mark delivered (OTP)", true);
            delivered.setOnClickListener(v -> deliveredDialog());
            root.addView(delivered);
            Button fail = Ui.button(this, "Failed delivery attempt", false);
            fail.setOnClickListener(v -> openForm("failure_reason", "Failed attempt", "/fail"));
            root.addView(fail);
        }
        Button refresh = Ui.button(this, "Refresh", false);
        refresh.setOnClickListener(v -> load());
        root.addView(refresh);
    }

    private void navigate() {
        String lat = Json.str(assignment, "latitude", "lat", "delivery_lat");
        String lng = Json.str(assignment, "longitude", "lng", "delivery_lng");
        JSONObject addr = order.optJSONObject("address_snapshot");
        if (lat.isEmpty() && addr != null) {
            lat = Json.str(addr, "latitude", "lat");
            lng = Json.str(addr, "longitude", "lng");
        }
        if (lat.isEmpty() || lng.isEmpty()) {
            toast("This order did not include map coordinates.");
            return;
        }
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("geo:" + lat + "," + lng + "?q=" + lat + "," + lng)));
        } catch (Exception e) {
            toast("No maps app is installed on this device.");
        }
    }

    private void changeAssignment(String suffix, JSONObject body, boolean accept) {
        String id = Json.str(assignment, "id");
        runApi(() -> ApiClient.get(this).post("/delivery/assignments/" + id + suffix, body), result -> {
            JSONObject data = Json.object(result);
            String deliveryId = Json.str(data, "delivery_id");
            if (deliveryId.isEmpty() && data.optJSONObject("delivery") != null) {
                deliveryId = Json.str(data.optJSONObject("delivery"), "id");
            }
            if (!deliveryId.isEmpty()) {
                try { assignment.put("delivery_id", deliveryId); } catch (Exception ignored) {}
            }
            if (accept) {
                assignment = merge(assignment, data);
                try { assignment.put("status", "ACCEPTED"); } catch (Exception ignored) {}
            }
            toast(accept ? "Assignment accepted." : "Assignment updated.");
            render();
        }, null);
    }

    private JSONObject merge(JSONObject original, JSONObject data) {
        JSONObject out = new JSONObject();
        java.util.Iterator<String> keys = original.keys();
        while (keys.hasNext()) {
            String k = keys.next();
            try { out.put(k, original.opt(k)); } catch (Exception ignored) {}
        }
        keys = data.keys();
        while (keys.hasNext()) {
            String k = keys.next();
            if ("delivery".equals(k) && data.opt(k) instanceof JSONObject) {
                // Keep delivery metadata separate; delivery_id is extracted above.
                continue;
            }
            try { out.put(k, data.opt(k)); } catch (Exception ignored) {}
        }
        return out;
    }

    private String deliveryId() {
        String id = Json.str(assignment, "delivery_id", "deliveryId");
        if (id.isEmpty() && assignment.optJSONObject("delivery") != null) {
            id = Json.str(assignment.optJSONObject("delivery"), "id");
        }
        return id;
    }

    private void deliveryAction(String suffix, JSONObject body) {
        deliveryAction(suffix, body, "");
    }

    private void deliveryAction(String suffix, JSONObject body, String localStatus) {
        String id = deliveryId();
        if (id.isEmpty()) {
            showFriendlyError(AppError.friendly("The delivery reference is not available yet. Refresh the assignment."), null);
            return;
        }
        runApi(() -> ApiClient.get(this).post("/deliveries/" + id + suffix, body),
                result -> {
                    toast("Updated.");
                    if (!localStatus.isEmpty()) {
                        try { assignment.put("status", localStatus); } catch (Exception ignored) {}
                        render();
                    } else load();
                }, null);
    }

    private void deliveredDialog() {
        if (deliveryId().isEmpty()) {
            showFriendlyError(AppError.friendly("The delivery reference is not available yet. Refresh the assignment."), null);
            return;
        }
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(Ui.dp(this, 18), Ui.dp(this, 12), Ui.dp(this, 18), Ui.dp(this, 12));
        form.addView(Ui.label(this, "Delivery OTP given by the customer"));
        EditText otp = Ui.edit(this, "OTP", "", false, false);
        otp.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        form.addView(otp);
        form.addView(Ui.label(this, "Proof note (optional)"));
        EditText note = Ui.edit(this, "Proof note", "", false, true);
        form.addView(note);
        new AlertDialog.Builder(this).setTitle("Confirm delivery")
                .setView(form)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Confirm", (d, w) -> {
                    try {
                        JSONObject body = new JSONObject();
                        body.put("delivery_otp", otp.getText().toString().trim());
                        String n = note.getText().toString().trim();
                        if (!n.isEmpty()) body.put("proof_note", n);
                        deliveryAction("/delivered", body);
                    } catch (Exception e) {
                        showFriendlyError(AppError.friendly("Please enter the OTP."), null);
                    }
                }).show();
    }

    private void openForm(String preset, String title, String suffix) {
        Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
        i.putExtra("fieldsPreset", preset);
        i.putExtra("title", title);
        i.putExtra("id", Json.str(assignment, "id"));
        i.putExtra("successMessage", "Recorded.");
        if ("/reject".equals(suffix)) {
            i.putExtra("endpoint", "/delivery/assignments/{id}/reject");
        } else {
            String delivery = deliveryId();
            if (delivery.isEmpty()) {
                showFriendlyError(AppError.friendly("The delivery reference is not available yet."), null);
                return;
            }
            i.putExtra("endpoint", "/deliveries/" + delivery + suffix);
        }
        startActivityForResult(i, FORM);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FORM && resultCode == RESULT_OK) load();
    }
}
