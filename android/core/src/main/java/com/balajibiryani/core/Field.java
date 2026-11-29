package com.balajibiryani.core;

import android.os.Parcel;
import android.os.Parcelable;

/** Declarative form field used by FormScreen. */
public final class Field implements Parcelable {
    public static final String TEXT = "text";
    public static final String PASSWORD = "password";
    public static final String NUMBER = "number";
    public static final String EMAIL = "email";
    public static final String TEXTAREA = "textarea";
    public static final String SELECT = "select";
    public static final String SWITCH = "switch";
    public static final String DATE = "date";

    public final String key;
    public final String label;
    public final String type;
    public final String value;
    public final boolean required;
    public final String[] options;

    public Field(String key, String label, String type, String value, boolean required, String[] options) {
        this.key = key;
        this.label = label;
        this.type = type;
        this.value = value == null ? "" : value;
        this.required = required;
        this.options = options == null ? new String[0] : options;
    }

    public static Field text(String key, String label, boolean required) {
        return new Field(key, label, TEXT, "", required, null);
    }
    public static Field text(String key, String label, String value, boolean required) {
        return new Field(key, label, TEXT, value, required, null);
    }
    public static Field password(String key, String label, boolean required) {
        return new Field(key, label, PASSWORD, "", required, null);
    }
    public static Field number(String key, String label, String value, boolean required) {
        return new Field(key, label, NUMBER, value, required, null);
    }
    public static Field select(String key, String label, String[] options, String value, boolean required) {
        return new Field(key, label, SELECT, value, required, options);
    }
    public static Field area(String key, String label, String value, boolean required) {
        return new Field(key, label, TEXTAREA, value, required, null);
    }
    public static Field toggle(String key, String label, boolean value) {
        return new Field(key, label, SWITCH, value ? "true" : "false", false, null);
    }

    protected Field(Parcel in) {
        key = in.readString();
        label = in.readString();
        type = in.readString();
        value = in.readString();
        required = in.readByte() != 0;
        options = in.createStringArray();
    }

    @Override public void writeToParcel(Parcel dest, int flags) {
        dest.writeString(key);
        dest.writeString(label);
        dest.writeString(type);
        dest.writeString(value);
        dest.writeByte((byte) (required ? 1 : 0));
        dest.writeStringArray(options);
    }

    @Override public int describeContents() { return 0; }

    public static final Creator<Field> CREATOR = new Creator<Field>() {
        @Override public Field createFromParcel(Parcel in) { return new Field(in); }
        @Override public Field[] newArray(int size) { return new Field[size]; }
    };
}
