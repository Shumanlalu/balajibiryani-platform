package com.balajibiryani.core;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.AdapterView;
import android.widget.Button;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

/** Generic, backend-driven list screen shared by all three apps. */
public class ListScreen extends ApiActivity {
    private JSONArray items = new JSONArray();
    private boolean resumedOnce;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        String title = extra("title");
        listScreen(title.isEmpty() ? "Balaji Biryani" : title);
        if (!extra("searchParam").isEmpty()) {
            search.setVisibility(View.VISIBLE);
            search.setHint(extra("searchHint").isEmpty() ? "Search" : extra("searchHint"));
            search.setOnEditorActionListener((v, actionId, event) -> {
                if (actionId == android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH
                        || actionId == android.view.inputmethod.EditorInfo.IME_ACTION_DONE) {
                    load();
                    return true;
                }
                return false;
            });
        }
        String actionLabel = extra("fabLabel");
        if (!actionLabel.isEmpty()) {
            Button action = findViewById(R.id.core_list_action);
            action.setText(actionLabel);
            action.setVisibility(View.VISIBLE);
            action.setOnClickListener(v -> onAction());
        }
        list.setAdapter(new Ui.JsonAdapter(this, items, this::bindRow));
        list.setOnItemClickListener(this::onItemClick);
        emptyView.setText(extra("emptyText").isEmpty() ? getString(R.string.core_empty) : extra("emptyText"));
        load();
    }

    @Override
    protected void onResume() {
        super.onResume();
        // Returning from a form or detail screen must show fresh backend data.
        if (resumedOnce) load();
        resumedOnce = true;
    }

    protected String endpoint() {
        return extra("endpoint").replace("{id}", extra("id"));
    }

    protected void load() {
        final String[] params = buildParams();
        runApi(() -> ApiClient.get(this).get(endpoint() + ApiClient.query((Object[]) params)),
                data -> {
                    items = Json.array(data);
                    ((Ui.JsonAdapter) list.getAdapter()).notifyDataSetChanged();
                    emptyView.setVisibility(items.length() == 0 ? View.VISIBLE : View.GONE);
                },
                this::load);
    }

    protected String[] buildParams() {
        JSONObject fixed = jsonExtra("query");
        java.util.List<String> out = new java.util.ArrayList<>();
        java.util.Iterator<String> keys = fixed.keys();
        while (keys.hasNext()) {
            String k = keys.next();
            out.add(k);
            out.add(String.valueOf(fixed.opt(k)));
        }
        String searchParam = extra("searchParam");
        if (!searchParam.isEmpty() && search != null && !search.getText().toString().trim().isEmpty()) {
            out.add(searchParam);
            out.add(search.getText().toString().trim());
        }
        return out.toArray(new String[0]);
    }

    protected void bindRow(View row, JSONObject item, int position) {
        TextView title = row.findViewById(R.id.core_row_title);
        TextView sub = row.findViewById(R.id.core_row_sub);
        TextView end = row.findViewById(R.id.core_row_end);
        String primary = Json.str(item, extra("titleKey"), "name", "title", "full_name", "subject", "item_name");
        if (primary.isEmpty()) {
            java.util.Iterator<String> keys = item.keys();
            while (keys.hasNext()) {
                String k = keys.next();
                if (!k.toLowerCase().startsWith("id")) {
                    primary = k.replace('_', ' ') + ": " + Json.str(item, k);
                    break;
                }
            }
        }
        title.setText(primary.isEmpty() ? "Item " + (position + 1) : primary);
        String secondary = Json.str(item, extra("subKey"), "description", "phone", "status", "created_at");
        sub.setText(secondary);
        String badge = Json.str(item, extra("endKey"), "total_cents", "status", "price_cents");
        if (badge.isEmpty()) {
            end.setVisibility(View.GONE);
        } else {
            end.setVisibility(View.VISIBLE);
            if (Json.bool(extra("endMoney"))) end.setText(Json.money(badge));
            else end.setText(Json.title(badge));
        }
    }

    protected void onItemClick(AdapterView<?> parent, View view, int position, long id) {
        JSONObject item = items.optJSONObject(position);
        if (item == null) return;
        if (Json.bool(extra("pickMode"))) {
            Intent result = new Intent();
            result.putExtra("item", item.toString());
            setResult(RESULT_OK, result);
            finish();
            return;
        }
        String detail = extra("detailActivity");
        if (detail.isEmpty()) return;
        try {
            Class<?> cls = Class.forName(detail).asSubclass(Activity.class);
            String idValue = Json.str(item, extra("idKey").isEmpty() ? "id" : extra("idKey"),
                    "public_id", "order_id", "ticket_no");
            android.content.Intent detailIntent = new android.content.Intent(this, cls);
            detailIntent.putExtra("id", idValue);
            detailIntent.putExtra("title", Json.str(item, "name", "title", "subject", "full_name"));
            detailIntent.putExtra("item", item.toString());
            JSONObject staticExtras = jsonExtra("detailExtras");
            java.util.Iterator<String> keys = staticExtras.keys();
            while (keys.hasNext()) {
                String k = keys.next();
                detailIntent.putExtra(k, String.valueOf(staticExtras.opt(k)));
            }
            startActivity(detailIntent);
        } catch (Exception e) {
            toast("This item cannot be opened right now.");
        }
    }

    protected void onAction() {
        String activity = extra("fabActivity");
        if (activity.isEmpty()) return;
        try {
            Class<?> cls = Class.forName(activity).asSubclass(Activity.class);
            Intent i = new Intent(this, cls);
            JSONObject extras = jsonExtra("fabExtras");
            java.util.Iterator<String> keys = extras.keys();
            while (keys.hasNext()) {
                String k = keys.next();
                i.putExtra(k, String.valueOf(extras.opt(k)));
            }
            startActivityForResult(i, 101);
        } catch (Exception e) {
            toast("Could not open that form.");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == 101 && resultCode == RESULT_OK) load();
    }
}
