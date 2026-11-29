package com.balajibiryani.core;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Small helpers for org.json. All app data comes from the API; these only read it safely. */
public final class Json {
    private Json() {}

    public static String str(JSONObject o, String... keys) {
        if (o == null) return "";
        for (String key : keys) {
            if (key == null) continue;
            Object v = pathValue(o, key);
            if (v != null && v != JSONObject.NULL) {
                String s = String.valueOf(v);
                if (!s.isEmpty() && !"null".equals(s)) return s;
            }
        }
        return "";
    }

    public static String str(JSONObject o, String key, String def) {
        String s = str(o, key);
        return s.isEmpty() ? def : s;
    }

    private static Object pathValue(JSONObject o, String key) {
        if (key.indexOf('.') < 0) return o.opt(key);
        String[] parts = key.split("\\.");
        Object cur = o;
        for (String p : parts) {
            if (!(cur instanceof JSONObject)) return null;
            cur = ((JSONObject) cur).opt(p);
        }
        return cur;
    }

    public static int integer(Object v) {
        if (v == null || v == JSONObject.NULL) return 0;
        if (v instanceof Number) return ((Number) v).intValue();
        try {
            String s = String.valueOf(v).trim();
            if (s.isEmpty()) return 0;
            if (s.contains(".")) return (int) Double.parseDouble(s);
            return Integer.parseInt(s);
        } catch (Exception ignored) {
            return 0;
        }
    }

    public static int integer(JSONObject o, String... keys) {
        return integer(strObject(o, keys));
    }

    public static long longValue(Object v) {
        if (v == null || v == JSONObject.NULL) return 0L;
        if (v instanceof Number) return ((Number) v).longValue();
        try {
            return Long.parseLong(String.valueOf(v).trim());
        } catch (Exception ignored) {
            return 0L;
        }
    }

    public static boolean bool(Object v) {
        if (v == null || v == JSONObject.NULL) return false;
        if (v instanceof Boolean) return (Boolean) v;
        String s = String.valueOf(v).toLowerCase(Locale.US);
        return "true".equals(s) || "1".equals(s) || "yes".equals(s);
    }

    public static boolean bool(JSONObject o, String... keys) {
        return bool(strObject(o, keys));
    }

    private static Object strObject(JSONObject o, String... keys) {
        if (o == null) return null;
        for (String key : keys) {
            Object v = pathValue(o, key);
            if (v != null && v != JSONObject.NULL) return v;
        }
        return null;
    }

    public static JSONObject object(Object v) {
        return v instanceof JSONObject ? (JSONObject) v : new JSONObject();
    }

    public static JSONArray array(Object v) {
        if (v instanceof JSONArray) return (JSONArray) v;
        JSONArray a = new JSONArray();
        if (v instanceof JSONObject) {
            JSONObject o = (JSONObject) v;
            Object items = o.opt("items");
            if (items instanceof JSONArray) return (JSONArray) items;
            Object list = o.opt("results");
            if (list instanceof JSONArray) return (JSONArray) list;
            // A single object is treated as one row.
            a.put(o);
        }
        return a;
    }

    public static List<JSONObject> objects(Object v) {
        JSONArray a = array(v);
        List<JSONObject> out = new ArrayList<>();
        for (int i = 0; i < a.length(); i++) {
            Object item = a.opt(i);
            if (item instanceof JSONObject) out.add((JSONObject) item);
        }
        return out;
    }

    /** Money is always integer paise on the wire. Never use floating point for it. */
    public static String money(Object cents) {
        long c = longValue(cents);
        long rupees = Math.abs(c) / 100;
        long paise = Math.abs(c) % 100;
        return (c < 0 ? "-Rs." : "Rs.") + rupees + String.format(Locale.US, ".%02d", paise);
    }

    public static String money(JSONObject o, String... keys) {
        return money(strObject(o, keys));
    }

    public static String title(String value) {
        if (value == null || value.isEmpty()) return "";
        String s = value.replace('_', ' ').replace('-', ' ');
        StringBuilder b = new StringBuilder();
        boolean upper = true;
        for (char c : s.toCharArray()) {
            if (Character.isLetterOrDigit(c)) {
                b.append(upper ? Character.toUpperCase(c) : Character.toLowerCase(c));
                upper = false;
            } else {
                b.append(c);
                upper = true;
            }
        }
        return b.toString();
    }

    public static JSONArray arrayOf(Object... values) {
        JSONArray a = new JSONArray();
        if (values != null) for (Object v : values) a.put(v == null ? JSONObject.NULL : v);
        return a;
    }

    public static JSONObject with(String key, Object value) {
        JSONObject o = new JSONObject();
        try {
            o.put(key, value == null ? JSONObject.NULL : value);
        } catch (Exception ignored) {}
        return o;
    }

    /** Human-readable order/address snapshot without inventing any address text. */
    public static String addressText(JSONObject snapshot) {
        if (snapshot == null) return "";
        String formatted = str(snapshot, "formatted_address");
        if (!formatted.isEmpty()) return formatted;
        StringBuilder b = new StringBuilder();
        for (String key : new String[]{"full_name", "house", "street", "area", "landmark", "city",
                "district", "state", "pincode", "line1", "line2"}) {
            String value = str(snapshot, key);
            if (value.isEmpty()) continue;
            if (b.length() > 0) b.append(", ");
            b.append(value);
        }
        return b.toString().trim();
    }
}
