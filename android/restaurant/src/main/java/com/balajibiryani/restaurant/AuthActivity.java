package com.balajibiryani.restaurant;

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

/** Restaurant sign in and registration with verification document metadata. */
public final class AuthActivity extends ApiActivity {
    private LinearLayout fieldsHost;
    private EditText username;
    private EditText password;
    private EditText email;
    private EditText phone;
    private EditText fullName;
    private EditText restaurantName;
    private EditText city;
    private EditText address;
    private EditText pincode;
    private EditText docType;
    private EditText docPath;
    private EditText mfa;
    private boolean registering;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Restaurant sign in", "Manage orders and your menu");
        fieldsHost = new LinearLayout(this);
        fieldsHost.setOrientation(LinearLayout.VERTICAL);
        root.addView(fieldsHost);
        buildFields();
        LinearLayout tabs = new LinearLayout(this);
        Button login = Ui.button(this, "Sign in", true);
        Button register = Ui.button(this, "Register restaurant", false);
        login.setOnClickListener(v -> { registering = false; buildFields(); sub("Manage orders and your menu"); });
        register.setOnClickListener(v -> { registering = true; buildFields(); sub("Create and verify your restaurant"); });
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
            fullName = Ui.edit(this, "Owner name", "", false, false);
            email = Ui.edit(this, "Email", "", false, false);
            phone = Ui.edit(this, "Phone", "", false, false);
            restaurantName = Ui.edit(this, "Restaurant name", "", false, false);
            city = Ui.edit(this, "City", "", false, false);
            address = Ui.edit(this, "Address line", "", false, false);
            pincode = Ui.edit(this, "PIN code", "", false, false);
            docType = Ui.edit(this, "Verification document type (FSSAI/PAN/...)", "", false, false);
            docPath = Ui.edit(this, "Document URL or uploaded path", "", false, false);
            EditText[] all = {fullName, email, phone, restaurantName, city, address, pincode, docType, docPath};
            String[] labels = {"Owner name", "Email", "Phone", "Restaurant name", "City", "Address",
                    "PIN code", "Document type", "Document path"};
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
            body.put("role", "restaurant");
            if (registering) {
                body.put("restaurant_name", restaurantName.getText().toString().trim());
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
                SessionStore session = new SessionStore(this);
                session.saveAuth(data);
                if (registering) submitVerificationMetadata();
                else goDashboard();
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Please check the details you entered."), null);
        }
    }

    private void submitVerificationMetadata() {
        try {
            JSONObject body = new JSONObject();
            body.put("restaurant_name", restaurantName.getText().toString().trim());
            body.put("address_line", address.getText().toString().trim());
            body.put("city", city.getText().toString().trim());
            body.put("pincode", pincode.getText().toString().trim());
            String type = docType.getText().toString().trim();
            String path = docPath.getText().toString().trim();
            if (!path.isEmpty()) body.put("documents", new JSONArray().put(path));
            body.put("document_type", type.isEmpty() ? "RESTAURANT_REGISTRATION" : type);
            runApi(() -> ApiClient.get(this).post("/restaurant/register", body),
                    data -> goDashboard(), null);
        } catch (Exception e) {
            goDashboard();
        }
    }

    private void goDashboard() {
        start(DashboardActivity.class);
        finish();
    }
}
