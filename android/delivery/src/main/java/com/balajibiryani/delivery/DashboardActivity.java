package com.balajibiryani.delivery;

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

import org.json.JSONObject;

/** Online toggle, verification state and offered/active assignments. */
public final class DashboardActivity extends ApiActivity {
    private LinearLayout statusBox;
    private LinearLayout offersBox;
    private LinearLayout activeBox;
    private Switch onlineSwitch;
    private boolean settingSwitch;
    private boolean approved;
    private boolean resumedOnce;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SessionStore session = new SessionStore(this);
        screen("Delivery dashboard", session.getUserName().isEmpty() ? "Partner" : session.getUserName());
        statusBox = new LinearLayout(this);
        statusBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(statusBox);
        onlineSwitch = new Switch(this);
        onlineSwitch.setText("Online - receive offers");
        onlineSwitch.setTextColor(getResources().getColor(com.balajibiryani.core.R.color.bb_ink));
        onlineSwitch.setOnCheckedChangeListener((b, checked) -> {
            if (settingSwitch) return;
            setOnline(checked);
        });
        root.addView(onlineSwitch);
        Ui.section(this, root, "Offers waiting for you");
        offersBox = new LinearLayout(this);
        offersBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(offersBox);
        Ui.section(this, root, "Active deliveries");
        activeBox = new LinearLayout(this);
        activeBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(activeBox);

        Ui.section(this, root, "More");
        Button history = Ui.button(this, "Delivery history", false);
        history.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "History", "endpoint", "/delivery/history",
                "titleKey", "public_id", "subKey", "created_at", "endKey", "status"));
        Button earnings = Ui.button(this, "Earnings", false);
        earnings.setOnClickListener(v -> start(com.balajibiryani.core.DetailScreen.class,
                "title", "Earnings", "endpoint", "/delivery/earnings"));
        Button issue = Ui.button(this, "Report an issue", false);
        issue.setOnClickListener(v -> {
            Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
            i.putExtra("title", "Report an issue");
            i.putExtra("endpoint", "/delivery/issues");
            i.putExtra("fieldsPreset", "issue_report");
            i.putExtra("successMessage", "Issue reported.");
            startActivityForResult(i, 61);
        });
        Button documents = Ui.button(this, "Verification documents", false);
        documents.setOnClickListener(v -> {
            Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
            i.putExtra("title", "Submit document");
            i.putExtra("endpoint", "/delivery/register");
            i.putExtra("fieldsPreset", "delivery_doc");
            i.putExtra("successMessage", "Document submitted for review.");
            startActivityForResult(i, 61);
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
        Button safety = Ui.button(this, getString(R.string.nav_safety), false);
        safety.setOnClickListener(v -> start(SafetyActivity.class));
        Button guide = Ui.button(this, "Replay guide", false);
        guide.setOnClickListener(v -> OnboardingOverlay.show(this, guideSteps(),
                new View[]{onlineSwitch, offersBox, history}, true, null));
        Button logout = Ui.button(this, "Sign out", true);
        logout.setOnClickListener(v -> logout());
        LinearLayout nav = new LinearLayout(this);
        nav.setOrientation(LinearLayout.VERTICAL);
        nav.addView(history);
        nav.addView(earnings);
        nav.addView(issue);
        nav.addView(documents);
        nav.addView(support);
        nav.addView(safety);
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

    private void setOnline(boolean value) {
        try {
            JSONObject body = new JSONObject();
            body.put("online", value);
            runApi(() -> ApiClient.get(this).post("/delivery/availability", body),
                    result -> toast(value ? "You are online." : "You are offline."),
                    () -> setOnline(value));
        } catch (Exception e) {
            showFriendlyError(com.balajibiryani.core.AppError.friendly("Could not change availability."), null);
        }
    }

    private void load() {
        // Status is readable before approval; assignment APIs are not.
        runApi(() -> ApiClient.get(this).get("/delivery/mine/status"), payload -> {
            JSONObject me = Json.object(payload);
            statusBox.removeAllViews();
            approved = Json.bool(me, "is_approved", "approved");
            String status = Json.str(me, "approval_status", approved ? "APPROVED" : "PENDING");
            statusBox.addView(Ui.text(this, Json.str(me, "full_name", "username", "Partner"), 20, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            statusBox.addView(Ui.text(this, "Verification: " + status, 15, true,
                    getResources().getColor(approved ? com.balajibiryani.core.R.color.bb_green
                            : com.balajibiryani.core.R.color.bb_orange_dark)));
            String vehicle = Json.str(me, "vehicle_type", "vehicle_number");
            if (vehicle.isEmpty()) {
                org.json.JSONArray rows = Json.array(me.opt("verifications"));
                for (JSONObject row : Json.objects(rows)) {
                    String note = Json.str(row, "note");
                    if (!note.isEmpty()) { vehicle = note; break; }
                }
            }
            if (!vehicle.isEmpty()) Ui.addPair(this, statusBox, "Vehicle", vehicle);
            for (JSONObject row : Json.objects(me.opt("verifications"))) {
                String note = Json.str(row, "note");
                String state = Json.str(row, "status");
                if (!note.isEmpty() && ("REJECTED".equalsIgnoreCase(state) || "DECLINED".equalsIgnoreCase(state))) {
                    Ui.addPair(this, statusBox, "Review note", note);
                }
            }
            settingSwitch = true;
            onlineSwitch.setChecked(Json.bool(me, "is_online", "online"));
            settingSwitch = false;
            if (!approved) {
                onlineSwitch.setVisibility(View.GONE);
                statusBox.addView(Ui.text(this,
                        "Deliveries unlock after verification. Submit your documents and check back soon.",
                        14, false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
                offersBox.setVisibility(View.GONE);
                activeBox.setVisibility(View.GONE);
            } else {
                onlineSwitch.setVisibility(View.VISIBLE);
                offersBox.setVisibility(View.VISIBLE);
                activeBox.setVisibility(View.VISIBLE);
                loadAssignments();
            }
            showGuide(guideSteps(), new View[]{onlineSwitch, offersBox, root}, () -> {});
        }, this::load);
    }

    private void loadAssignments() {
        runApi(() -> new Object[]{
                ApiClient.get(this).get(ApiClient.query("/delivery/assignments",
                        "status", "OFFERED", "limit", "20")),
                ApiClient.get(this).get(ApiClient.query("/delivery/assignments",
                        "status", "ACCEPTED", "limit", "20"))},
                parts -> {
                    renderAssignments(offersBox, parts[0], true);
                    renderAssignments(activeBox, parts[1], false);
                });
    }

    private void renderAssignments(LinearLayout box, Object payload, boolean offered) {
        box.removeAllViews();
        for (JSONObject a : Json.objects(payload)) {
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, "Order " + Json.str(a, "order_id", "public_id"), 15, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Assignment", Json.str(a, "id"));
            Ui.addPair(this, card, "Status", Json.title(Json.str(a, "status")));
            card.setOnClickListener(v -> start(AssignmentDetailActivity.class,
                    "id", Json.str(a, "id"), "item", a.toString(),
                    "title", "Assignment " + Json.str(a, "id")));
            box.addView(card);
        }
        if (box.getChildCount() == 0) {
            box.addView(Ui.text(this, offered ? "No offers right now." : "No active deliveries.",
                    14, false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
    }

    public static String[] guideSteps() {
        return new String[]{
                "Get verified|Your documents are reviewed before deliveries are offered.",
                "Go online|Use the switch to start receiving delivery offers.",
                "Take an assignment|Tap an offer to see pickup, navigation and OTP steps.",
                "Stay safe|Use the Safety tab for emergency help at any time."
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
        if (requestCode == 61 && resultCode == RESULT_OK) load();
    }
}
