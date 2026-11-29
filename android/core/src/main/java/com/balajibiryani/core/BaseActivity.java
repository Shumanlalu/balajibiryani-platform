package com.balajibiryani.core;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONObject;

import java.util.Locale;

/**
 * Every screen extends this. Provides loading, safe error dialogs, support contact,
 * notification polling and the shared onboarding guide. Raw exceptions are never shown.
 */
public abstract class BaseActivity extends Activity {
    private View progressRoot;
    private AlertDialog errorDialog;
    private boolean stopped;

    @Override
    protected void attachBaseContext(Context newBase) {
        String locale = new SessionStore(newBase).getLocale();
        if (locale == null || locale.isEmpty()) {
            super.attachBaseContext(newBase);
            return;
        }
        try {
            Configuration config = new Configuration(newBase.getResources().getConfiguration());
            config.setLocale(new Locale(locale));
            super.attachBaseContext(newBase.createConfigurationContext(config));
        } catch (Exception e) {
            super.attachBaseContext(newBase);
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        ApiClient.get(this); // resolve base url/session once
    }

    @Override
    public void setContentView(int layoutResID) {
        super.setContentView(layoutResID);
        installProgress();
    }

    @Override
    public void setContentView(View view) {
        super.setContentView(view);
        installProgress();
    }

    @Override
    protected void onResume() {
        super.onResume();
        stopped = false;
        if (new SessionStore(this).isLoggedIn()) NotificationPoll.get(this).start();
    }

    @Override
    protected void onPause() {
        stopped = true;
        NotificationPoll.get(this).stop();
        hideProgress();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        if (errorDialog != null && errorDialog.isShowing()) errorDialog.dismiss();
        super.onDestroy();
    }

    private void installProgress() {
        ViewGroup decor = (ViewGroup) getWindow().getDecorView();
        if (progressRoot != null) decor.removeView(progressRoot);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(0x55FFFFFF);
        ProgressBar bar = new ProgressBar(this);
        FrameLayout.LayoutParams bp = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT);
        bp.gravity = Gravity.CENTER;
        bar.setLayoutParams(bp);
        TextView caption = new TextView(this);
        caption.setText(getString(R.string.core_loading));
        caption.setTextColor(getResources().getColor(R.color.bb_orange_dark));
        caption.setTextSize(14);
        FrameLayout.LayoutParams cp = new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT,
                FrameLayout.LayoutParams.WRAP_CONTENT);
        cp.gravity = Gravity.CENTER;
        cp.topMargin = Ui.dp(this, 56);
        caption.setLayoutParams(cp);
        root.addView(bar);
        root.addView(caption);
        root.setVisibility(View.GONE);
        decor.addView(root, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));
        progressRoot = root;
    }

    protected void showProgress() {
        if (progressRoot != null && !stopped) progressRoot.setVisibility(View.VISIBLE);
    }

    protected void hideProgress() {
        if (progressRoot != null) progressRoot.setVisibility(View.GONE);
    }

    public <T> void runApi(Bg.Work<T> work, Bg.Callback<T> ok) {
        runApi(work, ok, null);
    }

    /** Retry is offered only when the error says it is safe AND the caller supplied a retry action. */
    public <T> void runApi(Bg.Work<T> work, Bg.Callback<T> ok, Runnable retry) {
        showProgress();
        Bg.run(work,
                value -> {
                    hideProgress();
                    if (!stopped && ok != null) ok.on(value);
                },
                error -> {
                    hideProgress();
                    if (!stopped) showFriendlyError(error, error.retryable ? retry : null);
                });
    }

    /** For optional sections (banners etc.) that should not blank the whole screen. */
    public <T> void runQuiet(Bg.Work<T> work, Bg.Callback<T> ok) {
        Bg.run(work,
                value -> { if (!stopped && ok != null) ok.on(value); },
                error -> { /* optional data: surface the main screen anyway */ });
    }

    public void showFriendlyError(AppError error, Runnable retry) {
        if (stopped || isFinishing()) return;
        if (errorDialog != null && errorDialog.isShowing()) errorDialog.dismiss();
        AlertDialog.Builder b = new AlertDialog.Builder(this);
        b.setTitle("Balaji Biryani");
        b.setMessage(error.getMessage());
        if (error.retryable && retry != null) {
            b.setPositiveButton(getString(R.string.core_retry), (d, w) -> retry.run());
        } else {
            b.setPositiveButton(getString(R.string.core_ok), null);
        }
        b.setNeutralButton(getString(R.string.core_help), (d, w) -> openSupport(error));
        errorDialog = b.create();
        errorDialog.show();
    }

    protected void openSupport(AppError error) {
        final JSONObject cached = new SessionStore(this).getSupport();
        Bg.run(() -> {
                    JSONObject cfg = ApiClient.get(BaseActivity.this).supportConfig();
                    return cfg.length() > 0 ? cfg : cached;
                },
                this::contactSupport,
                e -> contactSupport(cached));
    }

    private void contactSupport(JSONObject cfg) {
        String phone = Json.str(cfg, "phone", "support_phone");
        String email = Json.str(cfg, "email", "support_email");
        String url = Json.str(cfg, "contact_url", "url");
        try {
            Intent intent;
            if (!phone.isEmpty()) intent = new Intent(Intent.ACTION_DIAL, Uri.parse("tel:" + phone));
            else if (!email.isEmpty()) {
                intent = new Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:" + email));
                intent.putExtra(Intent.EXTRA_SUBJECT, "Balaji Biryani support");
            } else if (!url.isEmpty()) intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            else {
                Intent info = new Intent(this, SupportInfoActivity.class);
                info.putExtra("phone", phone);
                info.putExtra("email", email);
                intent = info;
            }
            startActivity(Intent.createChooser(intent, getString(R.string.core_help)));
        } catch (Exception e) {
            toast("Support is not configured yet. Please try the in-app support tickets.");
        }
    }

    protected void toast(String message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    /** Shows the short guide once per account (backend onboarding_done flag is authoritative). */
    protected void showGuide(String[] steps, View[] targets, Runnable after) {
        OnboardingOverlay.show(this, steps, targets, false, after);
    }

    protected void replayGuide(String[] steps, View[] targets) {
        OnboardingOverlay.show(this, steps, targets, true, null);
    }

    protected void open(Class<?> activity, String... extras) {
        Intent i = new Intent(this, activity);
        for (int n = 0; n + 1 < extras.length; n += 2) i.putExtra(extras[n], extras[n + 1]);
        startActivity(i);
    }
}
