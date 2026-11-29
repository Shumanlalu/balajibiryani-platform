package com.balajibiryani.core;

import android.content.Context;
import android.graphics.Color;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.EditText;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

/** Shared view helpers: consistent cards, labels and list rows without extra dependencies. */
public final class Ui {
    private Ui() {}

    public interface RowBinder {
        void bind(View row, JSONObject item, int position);
    }

    public static int dp(Context c, float value) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                c.getResources().getDisplayMetrics()));
    }

    public static TextView text(Context c, String value, float size, boolean bold, int color) {
        TextView t = new TextView(c);
        t.setText(value == null ? "" : value);
        t.setTextSize(TypedValue.COMPLEX_UNIT_SP, size);
        t.setTextColor(color);
        if (bold) t.setTypeface(null, android.graphics.Typeface.BOLD);
        t.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        return t;
    }

    public static TextView label(Context c, String value) {
        return text(c, value, 13, true, c.getResources().getColor(R.color.bb_muted));
    }

    public static TextView value(Context c, String value) {
        return text(c, value, 15, false, c.getResources().getColor(R.color.bb_ink));
    }

    public static Button button(Context c, String label, boolean primary) {
        Button b = new Button(c);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setBackgroundResource(primary ? R.drawable.bg_pill : R.drawable.bg_input);
        b.setTextColor(c.getResources().getColor(primary ? R.color.bb_orange_dark : R.color.bb_ink));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(c, 8);
        lp.rightMargin = dp(c, 8);
        b.setLayoutParams(lp);
        return b;
    }

    public static LinearLayout card(Context c) {
        LinearLayout card = new LinearLayout(c);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackgroundResource(R.drawable.bg_card);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(c, 10);
        card.setLayoutParams(lp);
        return card;
    }

    public static void addPair(Context c, LinearLayout parent, String key, String val) {
        if (val == null || val.isEmpty()) return;
        LinearLayout row = new LinearLayout(c);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setPadding(0, dp(c, 4), 0, dp(c, 4));
        TextView k = label(c, key);
        k.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.8f));
        TextView v = value(c, val);
        v.setLayoutParams(new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.2f));
        v.setGravity(Gravity.END);
        row.addView(k);
        row.addView(v);
        parent.addView(row);
    }

    public static TextView section(Context c, LinearLayout parent, String title) {
        TextView t = text(c, title, 16, true, c.getResources().getColor(R.color.bb_orange_dark));
        t.setPadding(2, Ui.dp(c, 12), 2, Ui.dp(c, 4));
        parent.addView(t);
        return t;
    }

    public static View divider(Context c) {
        View v = new View(c);
        v.setBackgroundColor(Color.parseColor("#EADBC8"));
        v.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 1));
        return v;
    }

    public static EditText edit(Context c, String hint, String value, boolean password, boolean multiline) {
        android.widget.EditText e = new android.widget.EditText(c);
        e.setHint(hint);
        e.setText(value == null ? "" : value);
        e.setTextColor(c.getResources().getColor(R.color.bb_ink));
        e.setBackgroundResource(R.drawable.bg_input);
        e.setPadding(dp(c, 12), dp(c, 12), dp(c, 12), dp(c, 12));
        int type = password ? InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD
                : InputType.TYPE_CLASS_TEXT;
        if (multiline) type |= InputType.TYPE_TEXT_FLAG_MULTI_LINE;
        e.setInputType(type);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = dp(c, 10);
        e.setLayoutParams(lp);
        return e;
    }

    public static class JsonAdapter extends BaseAdapter {
        private final Context context;
        private final JSONArray items;
        private final RowBinder binder;

        public JsonAdapter(Context context, JSONArray items, RowBinder binder) {
            this.context = context;
            this.items = items;
            this.binder = binder;
        }

        @Override public int getCount() { return items.length(); }
        @Override public Object getItem(int position) { return items.opt(position); }
        @Override public long getItemId(int position) { return position; }

        @Override public View getView(int position, View convertView, ViewGroup parent) {
            View v = convertView;
            if (v == null) v = android.view.LayoutInflater.from(context).inflate(R.layout.core_row, parent, false);
            Object o = items.opt(position);
            binder.bind(v, o instanceof JSONObject ? (JSONObject) o : new JSONObject(), position);
            return v;
        }
    }
}
