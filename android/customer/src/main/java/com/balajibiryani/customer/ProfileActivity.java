package com.balajibiryani.customer;

import android.content.Intent;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.OnboardingOverlay;
import com.balajibiryani.core.SessionStore;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

/** Profile, preferences, security, deletion request and guide replay. */
public final class ProfileActivity extends ApiActivity {
    private static final int FORM = 31;
    private LinearLayout infoBox;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(getString(R.string.nav_profile), "Account and preferences");
        infoBox = new LinearLayout(this);
        infoBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(infoBox);
        addNavigation();
        load();
    }

    private void addNavigation() {
        Button addresses = Ui.button(this, "Saved addresses", false);
        addresses.setOnClickListener(v -> start(CustomerAddressActivity.class, "mode", "manage"));
        Button notifications = Ui.button(this, getString(R.string.nav_notifications), false);
        notifications.setOnClickListener(v -> start(NotificationsActivity.class));
        Button tickets = Ui.button(this, "Support tickets", false);
        tickets.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "Support tickets", "endpoint", "/support/tickets",
                "titleKey", "subject", "subKey", "status", "endKey", "status",
                "detailActivity", "com.balajibiryani.core.SupportTicketActivity",
                "detailExtras", "{\"endpoint\":\"/support/tickets/{id}\",\"title\":\"Ticket\"}",
                "fabLabel", "New ticket", "fabActivity", "com.balajibiryani.core.FormScreen",
                "fabExtras", "{\"title\":\"New support ticket\",\"endpoint\":\"/support/tickets\","
                        + "\"fieldsPreset\":\"ticket_new\"}"));
        Button english = Ui.button(this, "English", false);
        english.setOnClickListener(v -> setLocale("en"));
        Button hindi = Ui.button(this, "Hindi", false);
        hindi.setOnClickListener(v -> setLocale("hi"));
        Button replay = Ui.button(this, "Replay the guide", false);
        replay.setOnClickListener(v -> OnboardingOverlay.show(this, guideSteps(), new android.view.View[]{
                addresses, tickets, notifications}, true, null));
        Button changePassword = Ui.button(this, "Change password", false);
        changePassword.setOnClickListener(v -> {
            Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
            i.putExtra("title", "Change password");
            i.putExtra("endpoint", "/users/me/change-password");
            i.putExtra("method", "POST");
            i.putExtra("fieldsPreset", "password_change");
            i.putExtra("successMessage", "Password updated. Please sign in again on other devices.");
            startActivityForResult(i, FORM);
        });
        Button deleteRequest = Ui.button(this, "Request account deletion", false);
        deleteRequest.setOnClickListener(v -> {
            Intent i = new Intent(this, com.balajibiryani.core.FormScreen.class);
            i.putExtra("title", "Delete account request");
            i.putExtra("endpoint", "/auth/delete-request");
            i.putExtra("fieldsPreset", "delete_request");
            i.putExtra("successMessage", "Your request has been recorded.");
            startActivityForResult(i, FORM);
        });
        Button logout = Ui.button(this, "Sign out", true);
        logout.setOnClickListener(v -> {
            final String refresh = new SessionStore(this).getRefresh();
            runApi(() -> {
                try {
                    JSONObject body = new JSONObject();
                    body.put("refresh", refresh);
                    ApiClient.get(this).post("/auth/logout", body);
                } catch (Exception ignored) {}
                return true;
            }, result -> {
                new SessionStore(this).logout();
                start(AuthActivity.class);
                finish();
            }, null);
        });
        infoBox.addView(addresses);
        infoBox.addView(notifications);
        infoBox.addView(tickets);
        LinearLayout langs = new LinearLayout(this);
        langs.addView(english);
        langs.addView(hindi);
        infoBox.addView(langs);
        infoBox.addView(replay);
        infoBox.addView(changePassword);
        infoBox.addView(deleteRequest);
        infoBox.addView(logout);
    }

    private void load() {
        runApi(() -> new Object[]{
                        ApiClient.get(this).get("/users/me"),
                        ApiClient.get(this).get("/users/me/preferences")},
                parts -> {
                    JSONObject user = Json.object(parts[0]);
                    if (user.has("data")) user = Json.object(parts[0]).optJSONObject("data");
                    JSONObject prefs = Json.object(parts[1]);
                    Ui.section(this, infoBox, "Account");
                    Ui.addPair(this, infoBox, "Name", Json.str(user, "full_name", "username"));
                    Ui.addPair(this, infoBox, "Username", Json.str(user, "username"));
                    Ui.addPair(this, infoBox, "Email", Json.str(user, "email"));
                    Ui.addPair(this, infoBox, "Phone", Json.str(user, "phone"));
                    Ui.addPair(this, infoBox, "Language", Json.str(prefs, "locale", "language"));
                    new SessionStore(this).saveUser(user);
                    new SessionStore(this).savePrefs(prefs);
                },
                this::load);
    }

    private void setLocale(String locale) {
        try {
            JSONObject body = new JSONObject();
            body.put("locale", locale);
            runApi(() -> ApiClient.get(this).patch("/users/me/preferences", body), result -> {
                new SessionStore(this).setLocale(locale);
                recreate();
            }, null);
        } catch (Exception e) {
            showFriendlyError(com.balajibiryani.core.AppError.friendly("Could not change the language."), null);
        }
    }

    public static String[] guideSteps() {
        return new String[]{
                "Your profile|Your account details and saved addresses live here.",
                "Get help|Open support tickets if something is not right.",
                "Stay updated|Alerts about your orders appear here."
        };
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FORM && resultCode == RESULT_OK) load();
    }
}
