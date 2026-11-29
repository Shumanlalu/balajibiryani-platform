package com.balajibiryani.restaurant;

import android.os.Bundle;
import android.os.Handler;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.SessionStore;
import com.balajibiryani.core.Ui;

public final class SplashActivity extends ApiActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Balaji Biryani for Restaurants", "Serve more, worry less");
        android.widget.TextView mark = Ui.text(this, "✦", 40, true,
                getResources().getColor(com.balajibiryani.core.R.color.bb_orange));
        mark.setGravity(android.view.Gravity.CENTER);
        mark.setPadding(0, Ui.dp(this, 72), 0, Ui.dp(this, 2));
        root.addView(mark);
        android.widget.TextView logo = Ui.text(this, "Balaji Biryani", 32, true,
                getResources().getColor(com.balajibiryani.core.R.color.bb_orange_dark));
        logo.setGravity(android.view.Gravity.CENTER);
        root.addView(logo);
        android.widget.TextView tag = Ui.text(this, "Kitchen console · Serve more, worry less.", 14, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        tag.setGravity(android.view.Gravity.CENTER);
        root.addView(tag);
        boolean loggedIn = new SessionStore(this).isLoggedIn();
        new Handler().postDelayed(() -> {
            if (isFinishing()) return;
            start(loggedIn ? DashboardActivity.class : AuthActivity.class);
            finish();
        }, 600);
    }
}
