package com.balajibiryani.restaurant;

import android.app.AlertDialog;
import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Switch;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Customisation groups/options for an item. The SPEC documents item CRUD but no separate
 * customisation endpoints, so groups are saved with the documented item PATCH endpoint.
 */
public final class CustomizationActivity extends ApiActivity {
    private JSONArray groups = new JSONArray();
    private LinearLayout groupsBox;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Customizations", "Options your customers can choose");
        groupsBox = new LinearLayout(this);
        groupsBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(groupsBox);
        Button addGroup = Ui.button(this, "Add group", true);
        addGroup.setOnClickListener(v -> addGroupDialog());
        root.addView(addGroup);
        Button save = Ui.button(this, "Save to item", true);
        save.setOnClickListener(v -> save());
        root.addView(save);
        load();
    }

    private void load() {
        String id = Json.str(jsonExtra("item"), "id");
        runApi(() -> ApiClient.get(this).get("/restaurant/mine/items/" + id), data -> {
            JSONObject item = Json.object(data);
            if (item.length() > 0) groups = item.optJSONArray("customization_groups") != null
                    ? item.optJSONArray("customization_groups") : new JSONArray();
            else groups = jsonExtra("item").optJSONArray("customization_groups") != null
                    ? jsonExtra("item").optJSONArray("customization_groups") : new JSONArray();
            render();
        }, this::load);
    }

    private void render() {
        groupsBox.removeAllViews();
        for (int i = 0; i < groups.length(); i++) {
            JSONObject group = groups.optJSONObject(i);
            final int gi = i;
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.str(group, "name", "Group"), 16, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Select", Json.str(group, "min_select") + " - " + Json.str(group, "max_select"));
            Ui.addPair(this, card, "Required", Json.bool(group, "is_required") ? "Yes" : "No");
            JSONArray options = group.optJSONArray("options");
            if (options != null) {
                for (int o = 0; o < options.length(); o++) {
                    JSONObject option = options.optJSONObject(o);
                    Ui.addPair(this, card, Json.str(option, "name", "Option"),
                            Json.money(option, "price_cents"));
                }
            }
            Button addOption = Ui.button(this, "Add option", false);
            addOption.setOnClickListener(v -> addOptionDialog(gi));
            Button deleteGroup = Ui.button(this, "Delete group", false);
            deleteGroup.setOnClickListener(v -> {
                groups.remove(gi);
                render();
            });
            LinearLayout row = new LinearLayout(this);
            row.addView(addOption);
            row.addView(deleteGroup);
            card.addView(row);
            groupsBox.addView(card);
        }
        if (groups.length() == 0) {
            groupsBox.addView(Ui.text(this, "No options yet. Add a group such as 'Size' or 'Extras'.", 14, false,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
        }
    }

    private void addGroupDialog() {
        LinearLayout form = formShell();
        EditText name = Ui.edit(this, "Group name", "", false, false);
        EditText min = Ui.edit(this, "Minimum selections", "0", false, false);
        min.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        EditText max = Ui.edit(this, "Maximum selections", "1", false, false);
        max.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        Switch required = new Switch(this);
        required.setText("Required");
        form.addView(name);
        form.addView(min);
        form.addView(max);
        form.addView(required);
        new AlertDialog.Builder(this).setTitle("New group").setView(form)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Add", (d, w) -> {
                    try {
                        JSONObject g = new JSONObject();
                        g.put("name", name.getText().toString().trim());
                        g.put("min_select", Json.integer(min.getText().toString()));
                        g.put("max_select", Json.integer(max.getText().toString()));
                        g.put("is_required", required.isChecked());
                        g.put("options", new JSONArray());
                        groups.put(g);
                        render();
                    } catch (Exception e) {
                        showFriendlyError(AppError.friendly("Could not add that group."), null);
                    }
                }).show();
    }

    private void addOptionDialog(int groupIndex) {
        JSONObject group = groups.optJSONObject(groupIndex);
        if (group == null) return;
        LinearLayout form = formShell();
        EditText name = Ui.edit(this, "Option name", "", false, false);
        EditText price = Ui.edit(this, "Extra price in paise", "0", false, false);
        price.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);
        form.addView(name);
        form.addView(price);
        new AlertDialog.Builder(this).setTitle("New option").setView(form)
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Add", (d, w) -> {
                    try {
                        JSONArray options = group.optJSONArray("options");
                        if (options == null) { options = new JSONArray(); group.put("options", options); }
                        JSONObject o = new JSONObject();
                        o.put("name", name.getText().toString().trim());
                        o.put("price_cents", Json.integer(price.getText().toString()));
                        o.put("is_available", true);
                        options.put(o);
                        render();
                    } catch (Exception e) {
                        showFriendlyError(AppError.friendly("Could not add that option."), null);
                    }
                }).show();
    }

    private LinearLayout formShell() {
        LinearLayout form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setPadding(Ui.dp(this, 18), Ui.dp(this, 12), Ui.dp(this, 18), Ui.dp(this, 12));
        return form;
    }

    private void save() {
        try {
            JSONObject body = new JSONObject();
            body.put("customization_groups", groups);
            runApi(() -> ApiClient.get(this).patch("/restaurant/mine/items/"
                    + Json.str(jsonExtra("item"), "id") + "/customizations", body),
                    result -> { toast("Customizations saved."); load(); }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not save customizations."), null);
        }
    }
}
