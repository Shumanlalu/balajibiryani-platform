package com.balajibiryani.core;

import android.os.Bundle;
import android.widget.TextView;

import org.json.JSONObject;

/** Fallback support screen when no dialer/email app is available. */
public final class SupportInfoActivity extends BaseActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.core_support);
        JSONObject cfg = new SessionStore(this).getSupport();
        String phone = getIntent().getStringExtra("phone");
        String email = getIntent().getStringExtra("email");
        if (phone == null || phone.isEmpty()) phone = Json.str(cfg, "phone", "support_phone");
        if (email == null || email.isEmpty()) email = Json.str(cfg, "email", "support_email");
        ((TextView) findViewById(R.id.core_support_phone)).setText("Phone: " + (phone.isEmpty() ? "Not configured" : phone));
        ((TextView) findViewById(R.id.core_support_email)).setText("Email: " + (email.isEmpty() ? "Not configured" : email));
        ((TextView) findViewById(R.id.core_support_note)).setText(
                "You can also create a support ticket inside the app. Please include your order or ticket number.");
    }
}
