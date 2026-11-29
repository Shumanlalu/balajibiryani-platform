package com.balajibiryani.delivery;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.Button;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

/** Static safety guidance plus the support phone from server config. */
public final class SafetyActivity extends ApiActivity {
    private LinearLayout contactBox;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(getString(R.string.nav_safety), "Your safety comes first");
        root.addView(Ui.text(this,
                "Before pickup\n"
                        + "- Check the item name and pickup address in the app.\n"
                        + "- Use the in-app navigation link; do not share personal contact details.\n\n"
                        + "At the doorstep\n"
                        + "- Ask for the delivery OTP before handing over the order.\n"
                        + "- If the customer is unavailable, use 'Failed delivery attempt'.\n\n"
                        + "Emergency\n"
                        + "- If you feel unsafe, stop the delivery and contact support immediately.\n"
                        + "- Location is only shared while an assignment is active in v1.",
                15, false, getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
        contactBox = new LinearLayout(this);
        contactBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(contactBox);
        runQuiet(() -> ApiClient.get(this).supportConfig(), cfg -> {
            String phone = Json.str(cfg, "phone", "support_phone");
            if (phone.isEmpty()) return;
            Button call = Ui.button(this, "Call support: " + phone, true);
            call.setOnClickListener(v -> {
                try { startActivity(new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + phone))); }
                catch (Exception e) { toast("No dialer is available."); }
            });
            contactBox.addView(call);
        });
    }
}
