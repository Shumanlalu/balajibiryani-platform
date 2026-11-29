package com.balajibiryani.restaurant;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Switch;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.OnboardingOverlay;
import com.balajibiryani.core.SessionStore;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Approval-aware kitchen dashboard with safe toggles and incoming orders. */
public final class DashboardActivity extends ApiActivity {
    private LinearLayout statusBox;
    private LinearLayout operationsBox;
    private LinearLayout ordersBox;
    private Switch openSwitch;
    private Switch pausedSwitch;
    private Switch busySwitch;
    private Button menuButton;
    private boolean approved;
    private boolean settingSwitch;
    private boolean resumedOnce;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SessionStore session = new SessionStore(this);
        screen("Kitchen dashboard", session.getUserName().isEmpty() ? "Your restaurant" : session.getUserName());
        statusBox = new LinearLayout(this);
        statusBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(statusBox);

        operationsBox = new LinearLayout(this);
        operationsBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(operationsBox);
        openSwitch = toggle("Restaurant open", "is_open");
        pausedSwitch = toggle("Paused (temporarily stop orders)", "is_paused");
        busySwitch = toggle("Busy mode", "busy_mode");
        operationsBox.addView(openSwitch);
        operationsBox.addView(pausedSwitch);
        operationsBox.addView(busySwitch);
        Ui.section(this, operationsBox, "Incoming orders");
        ordersBox = new LinearLayout(this);
        ordersBox.setOrientation(LinearLayout.VERTICAL);
        operationsBox.addView(ordersBox);

        Ui.section(this, root, "Manage");
        menuButton = Ui.button(this, getString(R.string.nav_menu), true);
        menuButton.setOnClickListener(v -> start(MenuActivity.class));
        Button orders = Ui.button(this, getString(R.string.nav_orders), false);
        orders.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "All orders", "endpoint", "/restaurant/mine/orders",
                "titleKey", "public_id", "subKey", "created_at", "endKey", "status",
                "detailActivity", "com.balajibiryani.restaurant.RestaurantOrderActivity", "idKey", "id"));
        Button hours = Ui.button(this, "Hours & holidays", false);
        hours.setOnClickListener(v -> start(HoursActivity.class));
        Button reports = Ui.button(this, getString(R.string.nav_reports), false);
        reports.setOnClickListener(v -> start(ReportsActivity.class));
        Button staff = Ui.button(this, "Staff", false);
        staff.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "Staff", "endpoint", "/restaurant/mine/staff",
                "titleKey", "username", "subKey", "role_code", "endKey", "is_active",
                "fabLabel", "Add staff", "fabActivity", "com.balajibiryani.core.FormScreen",
                "fabExtras", "{\"title\":\"Add staff\",\"endpoint\":\"/restaurant/mine/staff\","
                        + "\"fieldsPreset\":\"staff\"}"));
        Button verification = Ui.button(this, "Verification documents", false);
        verification.setOnClickListener(v -> {
            Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
            i.putExtra("title", "Submit verification document");
            i.putExtra("endpoint", "/restaurant/mine/verifications");
            i.putExtra("fieldsPreset", "verify_doc");
            i.putExtra("successMessage", "Document submitted for review.");
            startActivityForResult(i, 40);
        });
        Button support = Ui.button(this, getString(R.string.nav_support), false);
        support.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "Support tickets", "endpoint", "/support/tickets",
                "titleKey", "subject", "subKey", "status", "endKey", "status",
                "detailActivity", "com.balajibiryani.core.SupportTicketActivity",
                "detailExtras", "{\"endpoint\":\"/support/tickets/{id}\",\"title\":\"Ticket\"}",
                "fabLabel", "New ticket", "fabActivity", "com.balajibiryani.core.FormScreen",
                "fabExtras", "{\"title\":\"New ticket\",\"endpoint\":\"/support/tickets\","
                        + "\"fieldsPreset\":\"support_ticket\"}"));
        Button guide = Ui.button(this, "Replay guide", false);
        guide.setOnClickListener(v -> OnboardingOverlay.show(this, guideSteps(),
                new View[]{openSwitch, ordersBox, menuButton}, true, null));
        Button logout = Ui.button(this, "Sign out", true);
        logout.setOnClickListener(v -> logout());
        LinearLayout nav = new LinearLayout(this);
        nav.setOrientation(LinearLayout.VERTICAL);
        nav.addView(menuButton);
        nav.addView(orders);
        nav.addView(hours);
        nav.addView(reports);
        nav.addView(staff);
        nav.addView(verification);
        nav.addView(support);
        nav.addView(guide);
        nav.addView(logout);
        root.addView(nav);
        load();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (resumedOnce) load();
        resumedOnce = true;
    }

    private Switch toggle(String label, String field) {
        Switch s = new Switch(this);
        s.setText(label);
        s.setTextColor(getResources().getColor(com.balajibiryani.core.R.color.bb_ink));
        s.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 6));
        s.setTag(field);
        s.setOnCheckedChangeListener((button, checked) -> {
            if (settingSwitch) return;
            toggleField((String) button.getTag(), checked);
        });
        return s;
    }

    private void setSwitch(Switch s, boolean checked) {
        settingSwitch = true;
        s.setChecked(checked);
        settingSwitch = false;
    }

    private void toggleField(String field, boolean value) {
        try {
            JSONObject body = new JSONObject();
            body.put("field", field);
            body.put("value", value);
            runApi(() -> ApiClient.get(this).post("/restaurant/mine/toggle", body),
                    result -> toast("Updated."), this::load);
        } catch (Exception e) {
            showFriendlyError(com.balajibiryani.core.AppError.friendly("Could not change that setting."), null);
        }
    }

    private void load() {
        // The status endpoint is intentionally available before approval so a
        // pending owner sees their real verification state instead of a 403.
        runApi(() -> ApiClient.get(this).get("/restaurant/mine/status"), data -> {
            JSONObject statusPayload = Json.object(data);
            JSONObject restaurant = Json.object(statusPayload.opt("restaurant"));
            statusBox.removeAllViews();
            String status = Json.str(statusPayload, "approval_status", "verification_status");
            Object approvedFlag = statusPayload.opt("account_approved");
            approved = "APPROVED".equalsIgnoreCase(status)
                    && (approvedFlag == null || Json.bool(approvedFlag));
            statusBox.addView(Ui.text(this, Json.str(restaurant, "name", "restaurant_name"), 20, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            statusBox.addView(Ui.text(this, "Approval: " + (status.isEmpty() ? "PENDING" : status), 15, true,
                    getResources().getColor(approved ? com.balajibiryani.core.R.color.bb_green
                            : com.balajibiryani.core.R.color.bb_orange_dark)));
            Ui.addPair(this, statusBox, "City", Json.str(restaurant, "city"));
            Ui.addPair(this, statusBox, "Cuisine", Json.str(restaurant, "description"));
            JSONArray verifications = Json.array(statusPayload.opt("verifications"));
            for (JSONObject verification : Json.objects(verifications)) {
                String note = Json.str(verification, "note");
                if (!note.isEmpty()) Ui.addPair(this, statusBox, "Review note", note);
            }
            if (!approved) {
                operationsBox.setVisibility(View.GONE);
                statusBox.addView(Ui.text(this,
                        "Your restaurant is being verified. Kitchen tools unlock after approval.",
                        14, false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            } else {
                operationsBox.setVisibility(View.VISIBLE);
                loadApproved();
            }
            showGuideOnce();
        }, this::load);
    }

    private void loadApproved() {
        runApi(() -> ApiClient.get(this).get("/restaurant/mine"), data -> {
            JSONObject restaurant = Json.object(data);
            setSwitch(openSwitch, Json.bool(restaurant, "is_open"));
            setSwitch(pausedSwitch, Json.bool(restaurant, "is_paused"));
            setSwitch(busySwitch, Json.bool(restaurant, "busy_mode"));
            loadOrders();
        }, null);
    }

    private void loadOrders() {
        runApi(() -> ApiClient.get(this).get(ApiClient.query("/restaurant/mine/orders",
                "status", "APPROVED", "limit", "20")), data -> {
            ordersBox.removeAllViews();
            JSONArray orders = Json.array(data);
            for (JSONObject order : Json.objects(orders)) {
                LinearLayout card = Ui.card(this);
                card.addView(Ui.text(this, "Order " + Json.str(order, "public_id", "id"), 15, true,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                Ui.addPair(this, card, "Status", Json.title(Json.str(order, "status")));
                Ui.addPair(this, card, "Total", Json.money(order, "total_cents"));
                card.setOnClickListener(v -> start(RestaurantOrderActivity.class,
                        "id", Json.str(order, "id"), "title", "Order " + Json.str(order, "public_id")));
                ordersBox.addView(card);
            }
            if (orders.length() == 0) {
                ordersBox.addView(Ui.text(this, "No new orders right now.", 14, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            }
        });
    }

    private void showGuideOnce() {
        showGuide(guideSteps(), new View[]{openSwitch, ordersBox, menuButton}, () -> {});
    }

    public static String[] guideSteps() {
        return new String[]{
                "Approval first|Your kitchen tools unlock after the platform verifies your documents.",
                "Open or pause|Use these switches to tell customers whether you are taking orders.",
                "Menu and orders|Edit dishes here, then accept incoming orders one by one."
        };
    }

    private void logout() {
        try {
            JSONObject body = new JSONObject();
            body.put("refresh", new SessionStore(this).getRefresh());
            runApi(() -> {
                try { ApiClient.get(this).post("/auth/logout", body); } catch (Exception ignored) {}
                return true;
            }, result -> {
                new SessionStore(this).logout();
                start(AuthActivity.class);
                finish();
            }, null);
        } catch (Exception e) {
            new SessionStore(this).logout();
            start(AuthActivity.class);
            finish();
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 40 && resultCode == RESULT_OK) load();
    }
}
