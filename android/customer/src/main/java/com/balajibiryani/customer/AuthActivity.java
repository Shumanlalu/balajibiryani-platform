package com.balajibiryani.customer;

import android.app.AlertDialog;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.ServerUrlDialog;
import com.balajibiryani.core.SessionStore;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

/** Sign in, create an account, recover a password and finish MFA if the server asks for it. */
public final class AuthActivity extends ApiActivity {
    private LinearLayout fieldsHost;
    private EditText userField;
    private EditText passField;
    private EditText emailField;
    private EditText phoneField;
    private EditText nameField;
    private EditText mfaField;
    private EditText recoveryField;
    private String mode = "login";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Welcome to Balaji Biryani", "Sign in to order fresh food");
        fieldsHost = new LinearLayout(this);
        fieldsHost.setOrientation(LinearLayout.VERTICAL);
        root.addView(fieldsHost);
        buildFields();

        LinearLayout tabs = new LinearLayout(this);
        tabs.setOrientation(LinearLayout.HORIZONTAL);
        Button login = Ui.button(this, "Sign in", true);
        Button register = Ui.button(this, "Register", false);
        Button recover = Ui.button(this, "Forgot password", false);
        login.setOnClickListener(v -> switchMode("login"));
        register.setOnClickListener(v -> switchMode("register"));
        recover.setOnClickListener(v -> switchMode("recovery"));
        tabs.addView(login);
        tabs.addView(register);
        tabs.addView(recover);
        root.addView(tabs);
        Button submit = Ui.button(this, "Continue", true);
        submit.setOnClickListener(v -> submit());
        root.addView(submit);
        Button serverUrl = Ui.button(this, "Server URL", false);
        serverUrl.setOnClickListener(v -> ServerUrlDialog.show(this, null));
        root.addView(serverUrl);
        android.widget.TextView pending = Ui.text(this, "Google Sign-in: PENDING", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        pending.setPadding(0, Ui.dp(this, 14), 0, 0);
        root.addView(pending);
    }

    private void buildFields() {
        fieldsHost.removeAllViews();
        userField = Ui.edit(this, "Username", "", false, false);
        passField = Ui.edit(this, "Password", "", true, false);
        fieldsHost.addView(Ui.label(this, "Username"));
        fieldsHost.addView(userField);
        fieldsHost.addView(Ui.label(this, "Password"));
        fieldsHost.addView(passField);
        if ("register".equals(mode)) {
            nameField = Ui.edit(this, "Full name", "", false, false);
            emailField = Ui.edit(this, "Email (optional)", "", false, false);
            phoneField = Ui.edit(this, "Phone (optional)", "", false, false);
            emailField.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
            fieldsHost.addView(Ui.label(this, "Full name"));
            fieldsHost.addView(nameField);
            fieldsHost.addView(Ui.label(this, "Email"));
            fieldsHost.addView(emailField);
            fieldsHost.addView(Ui.label(this, "Phone"));
            fieldsHost.addView(phoneField);
        } else if ("recovery".equals(mode)) {
            recoveryField = Ui.edit(this, "Recovery token (if supplied by your admin)", "", false, false);
            fieldsHost.addView(Ui.label(this, "Recovery token - leave blank to request one"));
            fieldsHost.addView(recoveryField);
        }
        mfaField = Ui.edit(this, "6-digit authenticator code", "", false, false);
        mfaField.setVisibility(View.GONE);
        fieldsHost.addView(mfaField);
    }

    private void switchMode(String next) {
        mode = next;
        sub("login".equals(mode) ? "Sign in to order fresh food"
                : "register".equals(mode) ? "Create your customer account" : "Reset your password");
        buildFields();
    }

    private void submit() {
        String username = userField.getText().toString().trim();
        String password = passField.getText().toString().trim();
        if (username.isEmpty() || password.isEmpty()) {
            showFriendlyError(AppError.friendly("Please enter a username and password."), null);
            return;
        }
        if ("recovery".equals(mode)) {
            String token = recoveryField.getText().toString().trim();
            if (token.isEmpty()) forgot(username);
            else reset(token, password);
            return;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("username", username);
            body.put("password", password);
            if ("register".equals(mode)) {
                body.put("role", "customer");
                body.put("full_name", nameField.getText().toString().trim());
                if (emailField.length() > 0) body.put("email", emailField.getText().toString().trim());
                if (phoneField.length() > 0) body.put("phone", phoneField.getText().toString().trim());
            }
            if (mfaField.getVisibility() == View.VISIBLE && mfaField.length() > 0) {
                body.put("mfa_code", mfaField.getText().toString().trim());
            }
            String path = "register".equals(mode) ? "/auth/register" : "/auth/login";
            runApi(() -> ApiClient.get(this).postPublic(path, body), data -> {
                JSONObject d = Json.object(data);
                if (Json.bool(d, "mfa_required") && Json.str(d, "access").isEmpty()) {
                    mfaField.setVisibility(View.VISIBLE);
                    toast("Enter the 6-digit code from your authenticator app.");
                    return;
                }
                new SessionStore(this).saveAuth(data);
                start(HomeActivity.class);
                finish();
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Please check the details you entered."), null);
        }
    }

    private void forgot(String username) {
        try {
            JSONObject body = new JSONObject();
            body.put("username_or_email", username);
            runApi(() -> ApiClient.get(this).postPublic("/auth/password/forgot", body), data -> {
                String token = Json.str(Json.object(data), "recovery_token");
                String message = token.isEmpty()
                        ? "If that account exists, recovery instructions are on their way."
                        : "Dev recovery token: " + token + "\nEnter it below with your new password.";
                new AlertDialog.Builder(this).setTitle("Password recovery").setMessage(message)
                        .setPositiveButton("OK", null).show();
                if (!token.isEmpty()) recoveryField.setText(token);
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not start recovery."), null);
        }
    }

    private void reset(String token, String password) {
        try {
            JSONObject body = new JSONObject();
            body.put("recovery_token", token);
            body.put("new_password", password);
            runApi(() -> ApiClient.get(this).postPublic("/auth/password/reset", body), data -> {
                toast("Password updated. Please sign in.");
                switchMode("login");
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not reset the password."), null);
        }
    }
}
