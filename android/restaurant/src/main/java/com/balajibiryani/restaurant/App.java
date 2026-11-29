package com.balajibiryani.restaurant;

import android.app.Application;

import com.balajibiryani.core.Field;
import com.balajibiryani.core.FormPresets;

public final class App extends Application {
    @Override public void onCreate() {
        super.onCreate();
        FormPresets.put("verify_doc",
                Field.select("document_type", "Document type",
                        new String[]{"FSSAI", "PAN", "GST", "ADDRESS_PROOF", "OTHER"}, "", true),
                Field.text("document_path", "Document URL or uploaded path", true),
                Field.area("note", "Note", "", false));
        FormPresets.put("category",
                Field.text("name", "Category name", true),
                Field.area("description", "Description", "", false),
                Field.image("image_url", "Category image"),
                Field.number("sort_order", "Sort order", "0", false),
                Field.toggle("is_active", "Active", true));
        FormPresets.put("item",
                Field.text("name", "Item name", true),
                Field.area("description", "Description", "", false),
                Field.number("price_cents", "Price in paise", "0", true),
                Field.number("category_id", "Category id", "", false),
                Field.image("image_url", "Dish photo"),
                Field.toggle("is_vegetarian", "Vegetarian", true),
                Field.toggle("is_available", "Available", true),
                Field.toggle("track_stock", "Track stock", false),
                Field.number("stock_qty", "Stock quantity", "0", false),
                Field.number("prep_time_min", "Prep time (minutes)", "15", false),
                Field.number("sort_order", "Sort order", "0", false));
        FormPresets.put("staff",
                Field.text("username", "Staff username", true),
                Field.select("role_code", "Role", new String[]{"RESTAURANT_STAFF", "RESTAURANT_ADMIN"},
                        "RESTAURANT_STAFF", true));
        FormPresets.put("support_ticket",
                Field.select("category", "Category",
                        new String[]{"ORDER", "PAYMENT", "STAFF", "OTHER"}, "", true),
                Field.text("subject", "Subject", true),
                Field.area("description", "Description", "", true));
        FormPresets.put("reject_reason", Field.area("reason", "Reason", "", true));
    }
}
