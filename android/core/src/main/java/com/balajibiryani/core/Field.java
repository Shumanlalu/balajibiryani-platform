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
    public static final String IMAGE = "image";

    public final String key;
    public final String label;
    public final String type;
    public final String value;
    public final boolean required;
    public final String[] options;
    /** When present, these values are sent instead of the visible option labels. */
    public final String[] optionValues;

    public Field(String key, String label, String type, String value, boolean required,
                 String[] options, String[] optionValues) {
        this.key = key;
        this.label = label;
        this.type = type;
        this.value = value == null ? "" : value;
        this.required = required;
        this.options = options == null ? new String[0] : options;
        this.optionValues = optionValues == null ? new String[0] : optionValues;
    }

    public static Field text(String key, String label, boolean required) {
        return new Field(key, label, TEXT, "", required, null, null);
    }
    public static Field text(String key, String label, String value, boolean required) {
        return new Field(key, label, TEXT, value, required, null, null);
    }
    public static Field password(String key, String label, boolean required) {
        return new Field(key, label, PASSWORD, "", required, null, null);
    }
    public static Field number(String key, String label, String value, boolean required) {
        return new Field(key, label, NUMBER, value, required, null, null);
    }
    public static Field select(String key, String label, String[] options, String value, boolean required) {
        return new Field(key, label, SELECT, value, required, options, null);
    }
    /** Category-style picker: shows names to the merchant, sends stable ids to the API. */
    public static Field selectValues(String key, String label, String[] options, String[] values,
                                     String value, boolean required) {
        return new Field(key, label, SELECT, value, required, options, values);
    }
    public static Field area(String key, String label, String value, boolean required) {
        return new Field(key, label, TEXTAREA, value, required, null, null);
    }
    public static Field toggle(String key, String label, boolean value) {
        return new Field(key, label, SWITCH, value ? "true" : "false", false, null, null);
    }
    /** Camera/gallery upload field. The value is the server path returned by the upload API. */
    public static Field image(String key, String label) {
        return new Field(key, label, IMAGE, "", false, null, null);
    }

    protected Field(Parcel in) {
        key = in.readString();
        label = in.readString();
        type = in.readString();
        value = in.readString();
        required = in.readByte() != 0;
        options = in.createStringArray();
        optionValues = in.createStringArray();
    }

    @Override public void writeToParcel(Parcel dest, int flags) {
        dest.writeString(key);
        dest.writeString(label);
        dest.writeString(type);
        dest.writeString(value);
        dest.writeByte((byte) (required ? 1 : 0));
        dest.writeStringArray(options);
        dest.writeStringArray(optionValues);
    }

    @Override public int describeContents() { return 0; }

    public static final Creator<Field> CREATOR = new Creator<Field>() {
        @Override public Field createFromParcel(Parcel in) { return new Field(in); }
        @Override public Field[] newArray(int size) { return new Field[size]; }
    };
}
