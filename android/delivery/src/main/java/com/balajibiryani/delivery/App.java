package com.balajibiryani.delivery;

import android.app.Application;

import com.balajibiryani.core.Field;
import com.balajibiryani.core.FormPresets;

public final class App extends Application {
    @Override public void onCreate() {
        super.onCreate();
        FormPresets.put("delivery_doc",
                Field.select("document_type", "Document type",
                        new String[]{"AADHAAR", "PAN", "DRIVING_LICENSE", "ID_PROOF", "OTHER"}, "", true),
                Field.text("document_path", "Document URL or uploaded path", true),
                Field.area("note", "Note", "", false));
        FormPresets.put("reject_assignment",
                Field.area("reason", "Why are you rejecting this assignment?", "", true));
        FormPresets.put("failure_reason",
                Field.area("reason", "What happened at the doorstep?", "", true));
        FormPresets.put("issue_report",
                Field.number("order_id", "Order id", "", true),
                Field.area("description", "Describe the issue", "", true));
        FormPresets.put("support_ticket",
                Field.select("category", "Category", new String[]{"DELIVERY", "PAYMENT", "ACCOUNT", "OTHER"}, "", true),
                Field.text("subject", "Subject", true),
                Field.area("description", "Description", "", true));
    }
}
