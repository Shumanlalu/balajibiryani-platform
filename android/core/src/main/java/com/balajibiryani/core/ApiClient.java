package com.balajibiryani.core;

import android.content.Context;
import android.util.Log;

import org.json.JSONObject;
import org.json.JSONTokener;

import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

import javax.net.ssl.HttpsURLConnection;

/**
 * JSON API client using only HttpURLConnection and org.json.
 * Handles bearer tokens, one automatic refresh on 401, timeouts and the shared envelopes.
 */
public final class ApiClient {
    private static final String TAG = "BalajiBiryaniApi";
    private static final int CONNECT_TIMEOUT = 15000;
    private static final int READ_TIMEOUT = 25000;

    private static ApiClient instance;

    private final Context context;
    private final SessionStore session;
    private final String baseUrl;

    private ApiClient(Context context) {
        this.context = context.getApplicationContext();
        this.session = new SessionStore(this.context);
        this.baseUrl = resolveBaseUrl(this.context);
    }

    public static synchronized ApiClient get(Context context) {
        if (instance == null) instance = new ApiClient(context);
        return instance;
    }

    /** Call after the tester changes the server URL so the next call uses it. */
    public static synchronized void reset() { instance = null; }

    public static String resolveBaseUrl(Context context) {
        String value = "";
        // A URL saved in the app wins over the compiled default.
        try { value = new SessionStore(context).getApiBaseUrl(); } catch (Exception ignored) {}
        if (value.trim().isEmpty()) {
            int id = context.getResources().getIdentifier("api_base_url", "string", context.getPackageName());
            if (id != 0) {
                try { value = context.getString(id); } catch (Exception ignored) {}
            }
        }
        if (value.trim().isEmpty()) {
            try { value = context.getString(com.balajibiryani.core.R.string.api_base_url); } catch (Exception ignored) {}
        }
        value = value.trim();
        if (value.isEmpty()) return "";
        if (value.endsWith("/")) value = value.substring(0, value.length() - 1);
        if (!value.contains("/api/") && !value.endsWith("/api")) {
            value = value + "/api/v1";
        } else if (value.endsWith("/api")) {
            value = value + "/v1";
        }
        return value;
    }

    public String baseUrl() { return baseUrl; }
    public SessionStore session() { return session; }

    /** A conditional GET result. 304 keeps the caller's cached payload untouched. */
    public static final class Conditional {
        public final int status;
        public final String etag;
        public final Object data;
        Conditional(int status, String etag, Object data) {
            this.status = status;
            this.etag = etag;
            this.data = data;
        }
        public boolean notModified() { return status == 304; }
    }

    /**
     * GET with If-None-Match support. Location polling uses this so an unchanged
     * tracking snapshot costs one small 304 response instead of a full payload.
     */
    public Conditional getConditional(String path, String etag) throws AppError {
        Response first = once("GET", path, null, null, true, etag);
        if (first.status == 304) return new Conditional(304, etag, null);
        if (first.status == 401 && !session.getRefresh().isEmpty()) {
            if (!refresh()) {
                session.clear();
                throw new AppError("Your session expired. Please sign in again.", "AUTH_EXPIRED", false, "", "", 401);
            }
            Response second = once("GET", path, null, null, true, etag);
            if (second.status == 304) return new Conditional(304, etag, null);
            return unwrapConditional(second);
        }
        return unwrapConditional(first);
    }

    private Conditional unwrapConditional(Response r) throws AppError {
        if (r.status < 200 || r.status >= 300) throw AppError.from(r.errorObject, r.status, session.getSupport());
        Object data = r.body instanceof JSONObject ? ((JSONObject) r.body).opt("data") : null;
        return new Conditional(r.status, r.etag, data == null || data == JSONObject.NULL ? r.body : data);
    }

    public Object get(String path) throws AppError { return request("GET", path, null, null, true); }
    public Object getPublic(String path) throws AppError { return request("GET", path, null, null, false); }
    public Object post(String path, JSONObject body) throws AppError { return post(path, body, null); }
    public Object postPublic(String path, JSONObject body) throws AppError { return request("POST", path, body, null, false); }
    public Object post(String path, JSONObject body, String idempotencyKey) throws AppError {
        return request("POST", path, body, idempotencyKey, true);
    }
    public Object patch(String path, JSONObject body) throws AppError { return request("PATCH", path, body, null, true); }
    public Object put(String path, JSONObject body) throws AppError { return request("PUT", path, body, null, true); }
    public Object delete(String path) throws AppError { return request("DELETE", path, null, null, true); }

    /** Multipart image upload with the same auth, refresh and envelope handling as JSON calls. */
    public Object postImage(String path, byte[] bytes, String mime, String filename) throws AppError {
        String boundary = "----BalajiBiryani" + java.util.UUID.randomUUID().toString().replace("-", "");
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        try {
            writeAscii(out, "--" + boundary + "\r\n");
            writeAscii(out, "Content-Disposition: form-data; name=\"file\"; filename=\"" + filename + "\"\r\n");
            writeAscii(out, "Content-Type: " + mime + "\r\n\r\n");
            out.write(bytes);
            writeAscii(out, "\r\n--" + boundary + "--\r\n");
        } catch (IOException e) {
            throw AppError.from(e);
        }
        String contentType = "multipart/form-data; boundary=" + boundary;
        Response first = once("POST", path, null, out.toByteArray(), contentType, null, true, null);
        if (first.status != 401 || session.getRefresh().isEmpty()) return finish(first);
        if (!refresh()) {
            session.clear();
            throw new AppError("Your session expired. Please sign in again.", "AUTH_EXPIRED", false, "", "", 401);
        }
        Response second = once("POST", path, null, out.toByteArray(), contentType, null, true, null);
        return finish(second);
    }

    private static void writeAscii(ByteArrayOutputStream out, String value) throws IOException {
        out.write(value.getBytes(StandardCharsets.US_ASCII));
    }

    public JSONObject supportConfig() throws AppError {
        JSONObject envelope = Json.object(once("GET", "/support/config", null, null, false).body);
        JSONObject cfg = Json.object(envelope.opt("data"));
        if (cfg.length() == 0) cfg = envelope;
        session.saveSupport(cfg);
        return cfg;
    }

    /** Build an encoded query string. Values that are null or empty are skipped. */
    public static String query(Object... pairs) {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            String key = String.valueOf(pairs[i]);
            Object value = pairs[i + 1];
            if (value == null || String.valueOf(value).isEmpty()) continue;
            b.append(b.length() == 0 ? "?" : "&");
            b.append(encode(key)).append('=').append(encode(String.valueOf(value)));
        }
        return b.toString();
    }

    private static String encode(String s) {
        try { return URLEncoder.encode(s, "UTF-8"); }
        catch (Exception e) { return s.replace(" ", "%20"); }
    }

    private Object request(String method, String path, JSONObject body, String idempotencyKey, boolean authenticated)
            throws AppError {
        Response first = once(method, path, body, idempotencyKey, authenticated);
        if (first.status != 401 || !authenticated || session.getRefresh().isEmpty()) {
            return finish(first);
        }
        // A 401 means either expired access or no access. Rotate once, then retry once.
        if (!refresh()) {
            session.clear();
            throw new AppError("Your session expired. Please sign in again.", "AUTH_EXPIRED", false, "", "", 401);
        }
        Response second = once(method, path, body, idempotencyKey, true);
        if (second.status == 401) {
            session.clear();
            throw new AppError("Your session expired. Please sign in again.", "AUTH_EXPIRED", false, "", "", 401);
        }
        return finish(second);
    }

    private boolean refresh() {
        try {
            String refresh = session.getRefresh();
            JSONObject body = new JSONObject();
            body.put("refresh", refresh);
            Response r = once("POST", "/auth/refresh", body, null, false);
            if (r.status < 200 || r.status >= 300) return false;
            session.saveAuth(r.body);
            return !session.getAccess().isEmpty();
        } catch (Exception e) {
            Log.w(TAG, "Token refresh failed");
            return false;
        }
    }

    private Object finish(Response r) throws AppError {
        if (r.status < 200 || r.status >= 300) {
            throw AppError.from(r.errorObject, r.status, session.getSupport());
        }
        Object data = r.body instanceof JSONObject ? ((JSONObject) r.body).opt("data") : null;
        if (data == null || data == JSONObject.NULL) return r.body;
        return data;
    }

    private Response once(String method, String path, JSONObject body, String idempotencyKey, boolean authenticated)
            throws AppError {
        return once(method, path, body, null, null, idempotencyKey, authenticated, null);
    }

    private Response once(String method, String path, JSONObject body, String idempotencyKey, boolean authenticated,
                          String ifNoneMatch) throws AppError {
        return once(method, path, body, null, null, idempotencyKey, authenticated, ifNoneMatch);
    }

    private Response once(String method, String path, JSONObject body, byte[] rawBody, String contentType,
                          String idempotencyKey, boolean authenticated, String ifNoneMatch) throws AppError {
        HttpURLConnection conn = null;
        if (baseUrl == null || baseUrl.isEmpty()) {
            throw new AppError(
                    "Server URL is not set. Tap \"Server URL\" on the sign-in screen and enter the cloud backend address.",
                    "SERVER_URL_MISSING", false, "", "", 0);
        }
        try {
            String url = baseUrl + (path.startsWith("/") ? path : "/" + path);
            conn = (HttpURLConnection) new URL(url).openConnection();
            if (conn instanceof HttpsURLConnection) {
                // Default platform trust store; no custom/loose TrustManager.
                ((HttpsURLConnection) conn).setSSLSocketFactory(HttpsURLConnection.getDefaultSSLSocketFactory());
            }
            conn.setRequestMethod(method);
            conn.setConnectTimeout(CONNECT_TIMEOUT);
            conn.setReadTimeout(READ_TIMEOUT);
            conn.setInstanceFollowRedirects(false);
            conn.setUseCaches(false);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("X-BalajiBiryani-Client", "android/1");
            if (authenticated && !session.getAccess().isEmpty()) {
                conn.setRequestProperty("Authorization", "Bearer " + session.getAccess());
            }
            if (idempotencyKey != null && !idempotencyKey.isEmpty()) {
                conn.setRequestProperty("Idempotency-Key", idempotencyKey);
            }
            if (ifNoneMatch != null && !ifNoneMatch.isEmpty()) {
                conn.setRequestProperty("If-None-Match", ifNoneMatch);
            }
            boolean allowsBody = "POST".equals(method) || "PATCH".equals(method) || "PUT".equals(method)
                    || "DELETE".equals(method);
            byte[] bytes = rawBody != null ? rawBody
                    : (body != null ? body.toString().getBytes(StandardCharsets.UTF_8) : null);
            if (bytes != null && allowsBody) {
                conn.setRequestProperty("Content-Type",
                        contentType == null ? "application/json; charset=utf-8" : contentType);
                conn.setDoOutput(true);
                conn.setFixedLengthStreamingMode(bytes.length);
                OutputStream os = conn.getOutputStream();
                try {
                    os.write(bytes);
                    os.flush();
                } finally {
                    os.close();
                }
            }
            int status = conn.getResponseCode();
            String raw = status == 304 ? "" : read(conn);
            Object parsed = parse(raw);
            JSONObject error = null;
            if (parsed instanceof JSONObject && ((JSONObject) parsed).has("error")) {
                JSONObject envelope = (JSONObject) parsed;
                error = envelope.optJSONObject("error");
                JSONObject support = error == null ? null : error.optJSONObject("support");
                if (support != null && support.length() > 0) session.saveSupport(support);
            }
            return new Response(status, parsed, error, conn.getHeaderField("ETag"));
        } catch (SocketTimeoutException e) {
            throw AppError.from(e);
        } catch (IOException e) {
            throw AppError.from(e);
        } catch (Exception e) {
            throw AppError.from(e);
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static Object parse(String raw) {
        if (raw == null || raw.trim().isEmpty()) return new JSONObject();
        try {
            return new JSONTokener(raw).nextValue();
        } catch (Exception e) {
            Log.w(TAG, "Unparseable response: " + raw.substring(0, Math.min(120, raw.length())));
            return new JSONObject();
        }
    }

    private static String read(HttpURLConnection conn) throws IOException {
        InputStream in = conn.getErrorStream();
        if (in == null) in = conn.getInputStream();
        if (in == null) return "";
        BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        char[] buf = new char[2048];
        int n;
        while ((n = reader.read(buf)) != -1) out.write(new String(buf, 0, n).getBytes(StandardCharsets.UTF_8));
        reader.close();
        return out.toString("UTF-8");
    }

    private static final class Response {
        final int status;
        final Object body;
        final JSONObject errorObject;
        final String etag;
        Response(int status, Object body, JSONObject errorObject, String etag) {
            this.status = status;
            this.body = body;
            this.errorObject = errorObject;
            this.etag = etag;
        }
    }
}
