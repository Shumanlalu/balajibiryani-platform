package com.balajibiryani.core;

import org.json.JSONObject;

/** A safe, human readable error. Never carries exceptions or server internals to the UI. */
public final class AppError extends Exception {
    public final String code;
    public final boolean retryable;
    public final String phone;
    public final String email;
    public final int status;

    public AppError(String message, String code, boolean retryable, String phone, String email, int status) {
        super(message == null || message.isEmpty() ? "Something went wrong. Please try again." : message);
        this.code = code == null ? "" : code;
        this.retryable = retryable;
        this.phone = phone == null ? "" : phone;
        this.email = email == null ? "" : email;
        this.status = status;
    }

    public static AppError friendly(String message) {
        return new AppError(message, "", false, "", "", 0);
    }

    public static AppError from(Throwable t) {
        String name = t == null ? "" : t.getClass().getSimpleName();
        if ("SocketTimeoutException".equals(name) || "ConnectException".equals(name)
                || "UnknownHostException".equals(name) || "EOFException".equals(name)) {
            return new AppError("The network is taking a nap. Please check your connection and try again.",
                    "NETWORK", true, "", "", 0);
        }
        if ("SSLException".equals(name) || "SSLHandshakeException".equals(name)) {
            return new AppError("Secure connection could not be established. Please try again later.",
                    "TLS", true, "", "", 0);
        }
        if ("JSONException".equals(name)) {
            return new AppError("The server sent an unexpected reply. Please try again.", "BAD_RESPONSE", true, "", "", 0);
        }
        return new AppError("We could not reach Balaji Biryani just now. Please try again.", "NETWORK", true, "", "", 0);
    }

    public static AppError from(JSONObject errorObject, int status, JSONObject cachedSupport) {
        String code = Json.str(errorObject, "code");
        String message = Json.str(errorObject, "message", "That did not work. Please try again.");
        boolean retry = Json.bool(errorObject, "retryable") || status >= 500 || status == 429;
        JSONObject support = errorObject == null ? null : errorObject.optJSONObject("support");
        if (support == null || support.length() == 0) support = cachedSupport;
        String phone = Json.str(support, "phone", "contact_url");
        String email = Json.str(support, "email");
        if (status == 401 || status == 403) {
            retry = false;
            message = Json.str(errorObject, "message", "You are not allowed to do that. Please sign in again.");
        }
        if (status == 404) retry = false;
        if (status == 409) retry = false;
        return new AppError(message, code, retry, phone, email, status);
    }

    /** The caller still decides whether retrying the operation itself is safe. */
    public boolean safeToRetry() {
        return retryable;
    }
}
