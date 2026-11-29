package com.balajibiryani.core;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.Switch;

import org.json.JSONObject;

import java.util.ArrayList;

/** Generic form rendered from Field descriptors and submitted to a backend endpoint. */
public class FormScreen extends ApiActivity {
    private final ArrayList<View> controls = new ArrayList<>();
    private final ArrayList<Field> fields = new ArrayList<>();

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        String title = extra("title");
        screen(title.isEmpty() ? "Balaji Biryani" : title, extra("subtitle"));
        ArrayList<Field> passed = getIntent().getParcelableArrayListExtra("fields");
        if (passed != null && !passed.isEmpty()) fields.addAll(passed);
        else {
            String preset = extra("fieldsPreset");
            if (!preset.isEmpty()) {
                for (Field f : FormPresets.get(preset)) fields.add(f);
            }
        }
        JSONObject prefill = jsonExtra("item");
        for (Field f : fields) {
            String value = f.value;
            if (prefill.has(f.key) && !prefill.opt(f.key).equals(JSONObject.NULL)) {
                value = String.valueOf(prefill.opt(f.key));
            }
            root.addView(Ui.label(this, f.label + (f.required ? " *" : "")));
            View control = control(f, value);
            root.addView(control);
            controls.add(control);
        }
        Button submit = Ui.button(this, extra("submitLabel").isEmpty() ? "Save" : extra("submitLabel"), true);
        submit.setOnClickListener(v -> submit());
        root.addView(submit);
        if (!extra("note").isEmpty()) {
            android.widget.TextView note = Ui.text(this, extra("note"), 13, false,
                    getResources().getColor(R.color.bb_muted));
            note.setPadding(0, Ui.dp(this, 10), 0, 0);
            root.addView(note);
        }
    }

    private View control(Field f, String value) {
        if (Field.SELECT.equals(f.type)) {
            Spinner spinner = new Spinner(this);
            ArrayAdapter<String> adapter = new ArrayAdapter<>(this,
                    android.R.layout.simple_spinner_dropdown_item, f.options.length == 0 ? new String[]{""} : f.options);
            spinner.setAdapter(adapter);
            for (int i = 0; i < f.options.length; i++) {
                if (f.options[i].equals(value)) { spinner.setSelection(i); break; }
            }
            spinner.setTag(f.options.length == 0 ? "" : value);
            spinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
                @Override public void onItemSelected(AdapterView<?> parent, View view, int position, long id) {
                    parent.setTag(String.valueOf(parent.getItemAtPosition(position)));
                }
                @Override public void onNothingSelected(AdapterView<?> parent) {}
            });
            return spinner;
        }
        if (Field.SWITCH.equals(f.type)) {
            Switch toggle = new Switch(this);
            toggle.setChecked(Json.bool(value));
            toggle.setText("Enabled");
            toggle.setTextColor(getResources().getColor(R.color.bb_ink));
            toggle.setPadding(0, Ui.dp(this, 6), 0, Ui.dp(this, 14));
            return toggle;
        }
        boolean password = Field.PASSWORD.equals(f.type);
        boolean area = Field.TEXTAREA.equals(f.type);
        EditText e = Ui.edit(this, f.label, value, password, area);
        if (Field.NUMBER.equals(f.type)) {
            e.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        } else if (Field.EMAIL.equals(f.type)) {
            e.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS);
        } else if (Field.DATE.equals(f.type)) {
            e.setInputType(android.text.InputType.TYPE_CLASS_DATETIME | android.text.InputType.TYPE_DATETIME_VARIATION_DATE);
            e.setHint("YYYY-MM-DD");
        }
        return e;
    }

    protected JSONObject body() throws AppError {
        JSONObject body = jsonExtra("extraJson");
        for (int i = 0; i < fields.size(); i++) {
            Field f = fields.get(i);
            View view = controls.get(i);
            String value;
            if (view instanceof EditText) value = ((EditText) view).getText().toString().trim();
            else if (view instanceof Spinner) value = String.valueOf(view.getTag());
            else if (view instanceof Switch) value = ((Switch) view).isChecked() ? "true" : "false";
            else value = "";
            if (f.required && value.isEmpty()) {
                throw AppError.friendly(f.label + " is required.");
            }
            try {
                if (Field.NUMBER.equals(f.type) && !value.isEmpty()) body.put(f.key, Json.integer(value));
                else if (Field.SWITCH.equals(f.type)) body.put(f.key, Json.bool(value));
                else body.put(f.key, value);
            } catch (Exception ignored) {}
        }
        return body;
    }

    protected void submit() {
        try {
            JSONObject body = body();
            String method = extra("method").isEmpty() ? "POST" : extra("method").toUpperCase();
            JSONObject prefill = jsonExtra("item");
            String id = extra("id");
            if (id.isEmpty()) id = Json.str(prefill, "id");
            String endpoint = extra("endpoint").replace("{id}", id);
            Bg.Work<Object> work = () -> {
                if ("PATCH".equals(method)) return ApiClient.get(this).patch(endpoint, body);
                if ("PUT".equals(method)) return ApiClient.get(this).put(endpoint, body);
                return ApiClient.get(this).post(endpoint, body);
            };
            runApi(work, data -> {
                toast(extra("successMessage").isEmpty() ? "Saved." : extra("successMessage"));
                JSONObject result = Json.object(data);
                Intent out = new Intent();
                out.putExtra("data", result.toString());
                setResult(RESULT_OK, out);
                String next = extra("resultActivity");
                if (!next.isEmpty()) {
                    try {
                        Class<?> cls = Class.forName(next).asSubclass(Activity.class);
                        Intent i = new Intent(this, cls);
                        i.putExtra("id", Json.str(result, "id", "public_id", "ticket_no"));
                        i.putExtra("title", extra("title"));
                        i.putExtra("item", result.toString());
                        startActivity(i);
                    } catch (Exception ignored) {}
                }
                finish();
            }, null);
        } catch (AppError e) {
            showFriendlyError(e, null);
        }
    }
}
