package com.balajibiryani.restaurant;

import android.os.Bundle;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.Switch;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Opening hours and holidays, saved through the restaurant's PUT endpoints. */
public final class HoursActivity extends ApiActivity {
    private final JSONArray hours = new JSONArray();
    private final JSONArray holidays = new JSONArray();
    private LinearLayout hoursBox;
    private LinearLayout holidaysBox;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen("Hours & holidays", "Keep customers informed");

        Ui.section(this, root, "Add opening hours");
        Spinner day = new Spinner(this);
        day.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}));
        root.addView(day);
        EditText open = Ui.edit(this, "Open time (HH:MM)", "09:00", false, false);
        EditText close = Ui.edit(this, "Close time (HH:MM)", "22:00", false, false);
        root.addView(open);
        root.addView(close);
        Switch closed = new Switch(this);
        closed.setText("Closed this day");
        root.addView(closed);
        Button addHour = Ui.button(this, "Add to list", false);
        addHour.setOnClickListener(v -> {
            try {
                JSONObject h = new JSONObject();
                // Backend convention is 0=Sunday; the spinner starts at Monday.
                h.put("day_of_week", (day.getSelectedItemPosition() + 1) % 7);
                h.put("open_time", open.getText().toString().trim());
                h.put("close_time", close.getText().toString().trim());
                h.put("is_closed", closed.isChecked());
                hours.put(h);
                renderHours();
            } catch (Exception e) {
                showFriendlyError(AppError.friendly("Could not add those hours."), null);
            }
        });
        root.addView(addHour);
        hoursBox = new LinearLayout(this);
        hoursBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(hoursBox);
        Button saveHours = Ui.button(this, "Save hours", true);
        saveHours.setOnClickListener(v -> save("/restaurant/mine/hours", "hours", hours));
        root.addView(saveHours);

        Ui.section(this, root, "Add holiday");
        EditText date = Ui.edit(this, "Date (YYYY-MM-DD)", "", false, false);
        EditText reason = Ui.edit(this, "Reason", "", false, false);
        root.addView(date);
        root.addView(reason);
        Button addHoliday = Ui.button(this, "Add to list", false);
        addHoliday.setOnClickListener(v -> {
            try {
                JSONObject h = new JSONObject();
                h.put("date", date.getText().toString().trim());
                h.put("reason", reason.getText().toString().trim());
                holidays.put(h);
                renderHolidays();
            } catch (Exception e) {
                showFriendlyError(AppError.friendly("Could not add that holiday."), null);
            }
        });
        root.addView(addHoliday);
        holidaysBox = new LinearLayout(this);
        holidaysBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(holidaysBox);
        Button saveHolidays = Ui.button(this, "Save holidays", true);
        saveHolidays.setOnClickListener(v -> save("/restaurant/mine/holidays", "holidays", holidays));
        root.addView(saveHolidays);
        load();
    }

    private void load() {
        runApi(() -> ApiClient.get(this).get("/restaurant/mine"), data -> {
            JSONObject restaurant = Json.object(data);
            readInto(hours, restaurant.optJSONArray("restaurant_hours"));
            readInto(hours, restaurant.optJSONArray("hours"));
            readInto(holidays, restaurant.optJSONArray("restaurant_holidays"));
            readInto(holidays, restaurant.optJSONArray("holidays"));
            renderHours();
            renderHolidays();
        }, this::load);
    }

    private void readInto(JSONArray target, JSONArray source) {
        if (source == null || target.length() > 0) return;
        for (int i = 0; i < source.length(); i++) target.put(source.opt(i));
    }

    private void renderHours() {
        hoursBox.removeAllViews();
        for (int i = 0; i < hours.length(); i++) {
            JSONObject h = hours.optJSONObject(i);
            LinearLayout card = Ui.card(this);
            String[] names = {"Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"};
            int dayIndex = Json.integer(h, "day_of_week") % 7;
            if (dayIndex < 0) dayIndex += 7;
            card.addView(Ui.text(this, names[dayIndex] + ": "
                    + Json.str(h, "open_time") + " - " + Json.str(h, "close_time"), 14, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            Ui.addPair(this, card, "Closed", Json.bool(h, "is_closed") ? "Yes" : "No");
            final int index = i;
            Button remove = Ui.button(this, "Remove", false);
            remove.setOnClickListener(v -> { hours.remove(index); renderHours(); });
            card.addView(remove);
            hoursBox.addView(card);
        }
    }

    private void renderHolidays() {
        holidaysBox.removeAllViews();
        for (int i = 0; i < holidays.length(); i++) {
            JSONObject h = holidays.optJSONObject(i);
            LinearLayout card = Ui.card(this);
            card.addView(Ui.text(this, Json.str(h, "date") + " - " + Json.str(h, "reason"), 14, true,
                    getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
            final int index = i;
            Button remove = Ui.button(this, "Remove", false);
            remove.setOnClickListener(v -> { holidays.remove(index); renderHolidays(); });
            card.addView(remove);
            holidaysBox.addView(card);
        }
    }

    private void save(String endpoint, String key, JSONArray value) {
        try {
            JSONObject body = new JSONObject();
            body.put(key, value);
            runApi(() -> ApiClient.get(this).put(endpoint, body), result -> toast("Saved."), null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not save."), null);
        }
    }
}
