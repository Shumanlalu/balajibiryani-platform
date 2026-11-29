package com.balajibiryani.restaurant;

import android.os.Bundle;
import android.widget.Button;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.Ui;

/** Entry point for reports, payouts, staff and verification records. */
public final class ReportsActivity extends ApiActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(getString(R.string.nav_reports), "Business records from the server");
        Button reports = Ui.button(this, "Sales report", true);
        reports.setOnClickListener(v -> start(com.balajibiryani.core.DetailScreen.class,
                "title", "Sales report", "endpoint", "/restaurant/mine/reports"));
        Button payouts = Ui.button(this, "Payouts", false);
        payouts.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "Payouts", "endpoint", "/restaurant/mine/payouts",
                "titleKey", "period_start", "subKey", "reference", "endKey", "amount_cents",
                "endMoney", "true"));
        Button staff = Ui.button(this, "Staff", false);
        staff.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "Staff", "endpoint", "/restaurant/mine/staff",
                "titleKey", "username", "subKey", "role_code", "endKey", "is_active"));
        Button verifications = Ui.button(this, "Verification documents", false);
        verifications.setOnClickListener(v -> start(com.balajibiryani.core.ListScreen.class,
                "title", "Verifications", "endpoint", "/restaurant/mine/verifications",
                "titleKey", "document_type", "subKey", "status", "endKey", "status",
                "fabLabel", "Submit document", "fabActivity", "com.balajibiryani.core.FormScreen",
                "fabExtras", "{\"title\":\"Submit document\",\"endpoint\":\"/restaurant/mine/verifications\","
                        + "\"fieldsPreset\":\"verify_doc\"}"));
        root.addView(reports);
        root.addView(payouts);
        root.addView(staff);
        root.addView(verifications);
    }
}
