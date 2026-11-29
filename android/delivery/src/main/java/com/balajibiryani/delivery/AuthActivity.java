package com.balajibiryani.delivery;

import android.os.Bundle;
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

import org.json.JSONArray;
import org.json.JSONObject;

/** Delivery partner sign in and registration with verification document metadata. */
public final class AuthActivity extends ApiActivity {
    private LinearLayout fieldsHost;
    private EditText username;
    private EditText password;
    private EditText email;
    private EditText phone;
    private EditText fullName;
    private EditText vehicle;
    private EditText vehicleNumber;
    private EditText docType;
    private EditText docPath;
    private EditText mfa;
    private boolean registering;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Delivery partner sign in", "Find your next delivery");
        fieldsHost = new LinearLayout(this);
        fieldsHost.setOrientation(LinearLayout.VERTICAL);
        root.addView(fieldsHost);
        buildFields();
        LinearLayout tabs = new LinearLayout(this);
        Button login = Ui.button(this, "Sign in", true);
        Button register = Ui.button(this, "Register", false);
        login.setOnClickListener(v -> { registering = false; buildFields(); });
        register.setOnClickListener(v -> { registering = true; buildFields(); });
        tabs.addView(login);
        tabs.addView(register);
        root.addView(tabs);
        Button submit = Ui.button(this, "Continue", true);
        submit.setOnClickListener(v -> submit());
        root.addView(submit);
        Button serverUrl = Ui.button(this, "Server URL", false);
        serverUrl.setOnClickListener(v -> ServerUrlDialog.show(this, null));
        root.addView(serverUrl);
    }

    private void buildFields() {
        fieldsHost.removeAllViews();
        username = Ui.edit(this, "Username", "", false, false);
        password = Ui.edit(this, "Password", "", true, false);
        fieldsHost.addView(Ui.label(this, "Username"));
        fieldsHost.addView(username);
        fieldsHost.addView(Ui.label(this, "Password"));
        fieldsHost.addView(password);
        if (registering) {
            EditText[] all = {
                    fullName = Ui.edit(this, "Full name", "", false, false),
                    email = Ui.edit(this, "Email", "", false, false),
                    phone = Ui.edit(this, "Phone", "", false, false),
                    vehicle = Ui.edit(this, "Vehicle type (bike/scooter/...)", "", false, false),
                    vehicleNumber = Ui.edit(this, "Vehicle number", "", false, false),
                    docType = Ui.edit(this, "Document type", "", false, false),
                    docPath = Ui.edit(this, "Document URL or uploaded path", "", false, false)
            };
            String[] labels = {"Full name", "Email", "Phone", "Vehicle type", "Vehicle number",
                    "Document type", "Document path"};
            for (int i = 0; i < all.length; i++) {
                fieldsHost.addView(Ui.label(this, labels[i]));
                fieldsHost.addView(all[i]);
            }
        }
        mfa = Ui.edit(this, "Authenticator code (if required)", "", false, false);
        mfa.setVisibility(View.GONE);
        fieldsHost.addView(mfa);
    }

    private void submit() {
        String user = username.getText().toString().trim();
        String pass = password.getText().toString().trim();
        if (user.isEmpty() || pass.isEmpty()) {
            showFriendlyError(AppError.friendly("Enter a username and password."), null);
            return;
        }
        try {
            JSONObject body = new JSONObject();
            body.put("username", user);
            body.put("password", pass);
            body.put("role", "delivery");
            if (registering) {
                body.put("full_name", fullName.getText().toString().trim());
                if (email.length() > 0) body.put("email", email.getText().toString().trim());
                if (phone.length() > 0) body.put("phone", phone.getText().toString().trim());
            }
            if (mfa.getVisibility() == View.VISIBLE && mfa.length() > 0) body.put("mfa_code", mfa.getText().toString().trim());
            String path = registering ? "/auth/register" : "/auth/login";
            runApi(() -> ApiClient.get(this).postPublic(path, body), data -> {
                JSONObject d = Json.object(data);
                if (Json.bool(d, "mfa_required") && Json.str(d, "access").isEmpty()) {
                    mfa.setVisibility(View.VISIBLE);
                    toast("Enter your authenticator code.");
                    return;
                }
                new SessionStore(this).saveAuth(data);
                if (registering) submitDocuments();
                else goDashboard();
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Please check the details you entered."), null);
        }
    }

    private void submitDocuments() {
        try {
            JSONObject body = new JSONObject();
            String number = vehicleNumber.getText().toString().trim();
            body.put("vehicle_type", vehicle.getText().toString().trim()
                    + (number.isEmpty() ? "" : " · " + number));
            body.put("document_type", docType.getText().toString().trim());
            String path = docPath.getText().toString().trim();
            if (!path.isEmpty()) body.put("documents", new JSONArray().put(path));
            runApi(() -> ApiClient.get(this).post("/delivery/register", body),
                    result -> goDashboard(), null);
        } catch (Exception e) {
            goDashboard();
        }
    }

    private void goDashboard() {
        start(DashboardActivity.class);
        finish();
    }
}
