package com.balajibiryani.core;

import java.util.HashMap;
import java.util.Map;

/** Named form definitions so generic screens can be launched with simple string extras. */
public final class FormPresets {
    private static final Map<String, Field[]> PRESETS = new HashMap<>();

    private FormPresets() {}

    public static void put(String name, Field... fields) { PRESETS.put(name, fields); }

    public static Field[] get(String name) {
        Field[] f = PRESETS.get(name);
        return f == null ? new Field[0] : f;
    }
}
