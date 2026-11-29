package com.balajibiryani.core;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

/** Local session cache. Only tokens and display preferences are stored - never passwords. */
public final class SessionStore {
    private static final String NAME = "balajibiryani_session";
    private final SharedPreferences p;

    public SessionStore(Context context) {
        p = context.getApplicationContext().getSharedPreferences(NAME, Context.MODE_PRIVATE);
    }

    public void saveAuth(Object response) {
        JSONObject d = unwrap(response);
        String access = Json.str(d, "access", "access_token");
        String refresh = Json.str(d, "refresh", "refresh_token");
        if (!access.isEmpty()) saveTokens(access, refresh);
        Object user = first(d, "user");
        if (user != null) saveUser(user);
    }

    public void saveTokens(String access, String refresh) {
        SharedPreferences.Editor e = p.edit();
        if (access != null && !access.isEmpty()) e.putString("access", access);
        if (refresh != null && !refresh.isEmpty()) e.putString("refresh", refresh);
        e.apply();
    }

    public String getAccess() { return p.getString("access", ""); }
    public String getRefresh() { return p.getString("refresh", ""); }
    public boolean isLoggedIn() { return !getAccess().isEmpty(); }

    /** Public backend address chosen by the tester/admin. Never defaults to localhost. */
    public String getApiBaseUrl() { return p.getString("api_base_url", ""); }

    public void setApiBaseUrl(String value) {
        p.edit().putString("api_base_url", value == null ? "" : value.trim()).apply();
    }

    public void saveUser(Object user) {
        JSONObject u = Json.object(user);
        if (u.length() == 0) return;
        String role = detectRole(u);
        p.edit()
                .putString("user", u.toString())
                .putString("user_id", Json.str(u, "id", "public_id", "uuid"))
                .putString("role", role)
                .putString("name", Json.str(u, "full_name", "username", "name"))
                .putBoolean("approved", Json.bool(u, "is_approved", "approved"))
                .putBoolean("onboarding", Json.bool(u, "onboarding_done"))
                .apply();
        String locale = Json.str(u, "locale");
        if (!locale.isEmpty()) setLocale(locale);
    }

    private String detectRole(JSONObject u) {
        String role = Json.str(u, "role", "role_code");
        if (!role.isEmpty()) return role;
        JSONArray roles = u.optJSONArray("roles");
        if (roles == null && u.optJSONObject("user") != null) roles = u.optJSONObject("user").optJSONArray("roles");
        if (roles != null) {
            for (int i = 0; i < roles.length(); i++) {
                Object r = roles.opt(i);
                if (r instanceof JSONObject) {
                    String n = Json.str((JSONObject) r, "name", "code", "role");
                    if (!n.isEmpty()) return n;
                } else if (r != null && !String.valueOf(r).isEmpty()) {
                    return String.valueOf(r);
                }
            }
        }
        return "";
    }

    public JSONObject user() {
        try { return new JSONObject(p.getString("user", "{}")); }
        catch (Exception ignored) { return new JSONObject(); }
    }

    public String getUserId() { return p.getString("user_id", ""); }
    public String getRole() { return p.getString("role", ""); }
    public String getUserName() { return p.getString("name", ""); }
    public boolean isApproved() { return p.getBoolean("approved", false); }
    public boolean isOnboardingDone() { return p.getBoolean("onboarding", false); }
    public void setOnboardingDone(boolean done) { p.edit().putBoolean("onboarding", done).apply(); }

    public String getLocale() { return p.getString("locale", ""); }
    public void setLocale(String locale) { p.edit().putString("locale", locale).apply(); }

    public void savePrefs(Object prefs) {
        JSONObject o = Json.object(prefs);
        if (o.length() > 0) p.edit().putString("prefs", o.toString()).apply();
    }
    public JSONObject getPrefs() {
        try { return new JSONObject(p.getString("prefs", "{}")); }
        catch (Exception ignored) { return new JSONObject(); }
    }

    public void saveSupport(Object config) {
        JSONObject o = Json.object(config);
        if (o.length() > 0) p.edit().putString("support", o.toString()).apply();
    }
    public JSONObject getSupport() {
        try { return new JSONObject(p.getString("support", "{}")); }
        catch (Exception ignored) { return new JSONObject(); }
    }

    public String accountKey() {
        String id = getUserId();
        return id.isEmpty() ? "guest" : id;
    }

    public boolean guideSeenHere() {
        return p.getString("guide_seen_for", "").equals(accountKey());
    }
    public void markGuideSeenHere() { p.edit().putString("guide_seen_for", accountKey()).apply(); }

    public void clear() {
        // Keep the operator-selected backend and locale. These are connection
        // settings, not credentials: wiping them on logout made the next login
        // fail with SERVER_URL_MISSING after the app was restarted.
        String baseUrl = getApiBaseUrl();
        String locale = getLocale();
        p.edit().clear().apply();
        if (!baseUrl.isEmpty()) setApiBaseUrl(baseUrl);
        if (!locale.isEmpty()) setLocale(locale);
    }

    public void logout() {
        clear();
    }

    private static JSONObject unwrap(Object response) {
        if (response instanceof JSONObject) {
            JSONObject o = (JSONObject) response;
            Object d = o.opt("data");
            if (d instanceof JSONObject) return (JSONObject) d;
            return o;
        }
        return new JSONObject();
    }

    private static Object first(JSONObject o, String... keys) {
        for (String k : keys) {
            Object v = o.opt(k);
            if (v != null && v != JSONObject.NULL) return v;
        }
        return null;
    }
}
