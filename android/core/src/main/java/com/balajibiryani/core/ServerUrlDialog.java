package com.balajibiryani.core;

import android.app.Activity;
import android.app.AlertDialog;
import android.text.InputType;
import android.widget.EditText;
import android.widget.Toast;

/** Lets a tester point the installed APK at the remotely hosted backend, without localhost. */
public final class ServerUrlDialog {
    private ServerUrlDialog() {}

    public static void show(Activity activity, Runnable onSaved) {
        EditText input = new EditText(activity);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        input.setSingleLine(true);
        input.setHint("https://api.yourdomain.com");
        input.setText(new SessionStore(activity).getApiBaseUrl());

        new AlertDialog.Builder(activity)
                .setTitle("Server URL")
                .setMessage("Enter the public HTTPS address of the Balaji Biryani cloud backend. "
                        + "Localhost and emulator addresses are not accepted.")
                .setView(input)
                .setPositiveButton("Save", (dialog, which) -> {
                    String value = input.getText().toString().trim();
                    if (!isAcceptable(value)) {
                        Toast.makeText(activity,
                                "Enter a public http(s) URL, not localhost.", Toast.LENGTH_LONG).show();
                        return;
                    }
                    new SessionStore(activity).setApiBaseUrl(value);
                    ApiClient.reset();
                    Toast.makeText(activity, "Server URL saved.", Toast.LENGTH_SHORT).show();
                    if (onSaved != null) onSaved.run();
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private static boolean isAcceptable(String value) {
        String lower = value.toLowerCase();
        if (!lower.startsWith("https://") && !lower.startsWith("http://")) return false;
        return !lower.contains("localhost")
                && !lower.contains("127.0.0.1")
                && !lower.contains("10.0.2.2")
                && !lower.matches("https?://192\\.168\\..*")
                && !lower.matches("https?://10\\..*");
    }
}
