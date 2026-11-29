package com.balajibiryani.customer;

import android.app.Application;

import com.balajibiryani.core.Field;
import com.balajibiryani.core.FormPresets;

/** Registers reusable form definitions before any generic screen is opened. */
public final class App extends Application {
    @Override public void onCreate() {
        super.onCreate();
        FormPresets.put("address_new",
                Field.text("label", "Label (Home/Work)", true),
                Field.text("line1", "Address line 1", true),
                Field.text("line2", "Address line 2", "", false),
                Field.text("landmark", "Landmark", "", false),
                Field.text("city", "City", true),
                Field.text("pincode", "PIN code", true),
                Field.area("instructions", "Delivery instructions", "", false),
                Field.toggle("is_default", "Make default address", false));
        FormPresets.put("ticket_new",
                Field.select("category", "Category", new String[]{"DELIVERY", "ORDER", "PAYMENT", "ACCOUNT", "OTHER"}, "", true),
                Field.text("subject", "Subject", true),
                Field.area("description", "What happened?", "", true));
        FormPresets.put("review_new",
                Field.number("rating", "Rating (1-5)", "5", true),
                Field.area("comment", "Your review", "", false));
        FormPresets.put("report_new",
                Field.select("issue_type", "Issue", new String[]{"MISSING", "WRONG", "DAMAGED", "DELAY", "OTHER"}, "", true),
                Field.text("item_name", "Item name (optional)", "", false),
                Field.area("description", "Describe the issue", "", true));
        FormPresets.put("cancel_reason",
                Field.area("reason", "Why are you cancelling?", "", true));
        FormPresets.put("delete_request",
                Field.area("reason", "Reason for account deletion", "", true));
        FormPresets.put("password_change",
                Field.password("old_password", "Current password", true),
                Field.password("new_password", "New password", true));
    }
}
