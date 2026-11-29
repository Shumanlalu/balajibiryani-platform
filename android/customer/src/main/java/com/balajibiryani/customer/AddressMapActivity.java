package com.balajibiryani.customer;

import android.Manifest;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.DeviceLocation;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.MapController;
import com.balajibiryani.core.MapGeoJson;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

import org.maplibre.android.maps.MapView;

/**
 * Address editor backed by OpenStreetMap: current location, search, a pin that
 * can be moved by tapping the map, and full manual entry. Nothing is invented:
 * a confirmed coordinate is sent with the address and stored exactly.
 */
public final class AddressMapActivity extends ApiActivity {
    private static final int LOCATION_PERMISSION = 4301;

    private MapView mapView;
    private MapController mapController;
    private LinearLayout resultsBox;
    private EditText searchBox;
    private TextView statusText;
    private EditText label, fullName, house, street, area, landmark;
    private EditText city, district, state, pincode, contact, line1, line2, instructions;
    private CheckBox defaultBox;
    private JSONObject original = new JSONObject();
    private String addressId = "";
    private boolean pickMode;
    private double latitude = Double.NaN;
    private double longitude = Double.NaN;
    private float accuracy = 0f;
    private String locationSource = "manual";
    private boolean approximate;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        pickMode = "pick".equals(extra("mode"));
        original = jsonExtra("item");
        addressId = Json.str(original, "id");
        screen(addressId.isEmpty() ? "Add address" : "Edit address",
                "Find the spot on the map, then confirm the details");

        LinearLayout searchRow = new LinearLayout(this);
        searchRow.setOrientation(LinearLayout.HORIZONTAL);
        searchBox = Ui.edit(this, "Search area, street, village or PIN", "", false, false);
        searchBox.setLayoutParams(new LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        Button search = Ui.button(this, "Search", true);
        Button here = Ui.button(this, "Use my location", false);
        searchRow.addView(searchBox);
        searchRow.addView(search);
        searchRow.addView(here);
        root.addView(searchRow);
        search.setOnClickListener(v -> search());
        here.setOnClickListener(v -> useCurrentLocation());

        statusText = Ui.text(this, "No pin set yet. Search, tap the map, or use your location.", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        root.addView(statusText);

        LinearLayout mapCard = Ui.card(this);
        mapView = new MapView(this);
        mapView.setLayoutParams(new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT,
                Ui.dp(this, 260)));
        mapCard.addView(mapView);
        root.addView(mapCard);
        mapView.onCreate(savedInstanceState);
        mapController = new MapController(this, mapView);
        mapController.setTapListener((lat, lng) -> {
            latitude = lat;
            longitude = lng;
            locationSource = "manual";
            accuracy = 0f;
            approximate = false;
            mapController.setPicker(lat, lng);
            statusText.setText("Pin moved to " + String.format(java.util.Locale.US, "%.6f, %.6f", lat, lng)
                    + ". Refine the address below.");
            reverseGeocode();
        });

        resultsBox = new LinearLayout(this);
        resultsBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(resultsBox);

        Ui.section(this, root, "Confirm address details");
        LinearLayout form = Ui.card(this);
        label = addField(form, "Label (Home/Work/Other)", "label");
        fullName = addField(form, "Full name", "full_name");
        house = addField(form, "House / flat / building", "house");
        street = addField(form, "Street", "street");
        area = addField(form, "Area / locality", "area");
        landmark = addField(form, "Landmark", "landmark");
        city = addField(form, "City / town / village", "city");
        district = addField(form, "District", "district");
        state = addField(form, "State", "state");
        pincode = addField(form, "PIN code", "pincode");
        contact = addField(form, "Contact number", "contact");
        line1 = addField(form, "Address line 1", "line1");
        line2 = addField(form, "Address line 2", "line2");
        instructions = addField(form, "Delivery instructions", "instructions");
        defaultBox = new CheckBox(this);
        defaultBox.setText("Make this my default address");
        defaultBox.setChecked(Json.bool(original, "is_default"));
        form.addView(defaultBox);
        root.addView(form);

        Button save = Ui.button(this, "Save address", true);
        save.setOnClickListener(v -> save());
        root.addView(save);
        Button manual = Ui.button(this, "Enter address manually (no location)", false);
        manual.setOnClickListener(v -> showManualHelp());
        root.addView(manual);

        prefill();
        double savedLat = MapGeoJson.number(original.opt("latitude"));
        double savedLng = MapGeoJson.number(original.opt("longitude"));
        if (MapGeoJson.valid(savedLat, savedLng)) {
            latitude = savedLat;
            longitude = savedLng;
            accuracy = (float) MapGeoJson.number(original.opt("accuracy_m"));
            locationSource = Json.str(original, "location_source", "source");
            if (locationSource.isEmpty()) locationSource = "manual";
            mapController.setPicker(savedLat, savedLng);
            statusText.setText("Saved pin: " + String.format(java.util.Locale.US, "%.6f, %.6f", savedLat, savedLng));
        }
    }

    private EditText addField(LinearLayout parent, String hint, String key) {
        EditText field = Ui.edit(this, hint, Json.str(original, key), false,
                "instructions".equals(key));
        parent.addView(field);
        return field;
    }

    private void prefill() {
        if (Json.str(original, "line1").isEmpty()) {
            String composed = join(" ", Json.str(original, "house"), Json.str(original, "street"),
                    Json.str(original, "area"));
            if (!composed.isEmpty()) line1.setText(composed);
        }
    }

    private static String join(String separator, String... values) {
        StringBuilder b = new StringBuilder();
        for (String value : values) {
            if (value == null || value.trim().isEmpty()) continue;
            if (b.length() > 0) b.append(separator);
            b.append(value.trim());
        }
        return b.toString();
    }

    private void search() {
        String query = searchBox.getText().toString().trim();
        if (query.length() < 2) {
            showFriendlyError(AppError.friendly("Type at least two characters to search."), null);
            return;
        }
        String basePath = ApiClient.query("/geo/search", "q", query, "limit", 5);
        String searchPath = MapGeoJson.valid(latitude, longitude)
                ? basePath + "&latitude=" + latitude + "&longitude=" + longitude
                : basePath;
        runApi(() -> ApiClient.get(this).get(searchPath), data -> {
            java.util.List<JSONObject> items = Json.objects(data);
            resultsBox.removeAllViews();
            if (items.isEmpty()) {
                resultsBox.addView(Ui.text(this,
                        "No OpenStreetMap match found. Move the pin and enter the address yourself.", 13,
                        false, getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
                return;
            }
            for (JSONObject result : items) {
                if (result == null) continue;
                Button b = Ui.button(this, Json.str(result, "display_name"), false);
                b.setOnClickListener(v -> {
                    applyGeocode(result, true);
                    mapController.focus(latitude, longitude);
                });
                resultsBox.addView(b);
            }
        }, this::search);
    }

    private void requestLocationPermission() {
        new AlertDialog.Builder(this).setTitle("Use your location?")
                .setMessage("We use Android location only to place your address pin. You may grant approximate "
                        + "location; move the pin to the exact spot before saving. If you deny, search or manual "
                        + "entry still work.")
                .setPositiveButton("Continue", (d, w) -> DeviceLocation.request(this, LOCATION_PERMISSION))
                .setNegativeButton("Not now", (d, w) -> statusText.setText(
                        "Location permission not granted. Search or tap the map to set the address."))
                .show();
    }

    private void useCurrentLocation() {
        if (!DeviceLocation.anyGranted(this)) {
            requestLocationPermission();
            return;
        }
        statusText.setText("Getting your location…");
        DeviceLocation.current(this, new DeviceLocation.Callback() {
            @Override public void onLocation(DeviceLocation.Fix fix) {
                if (fix == null) {
                    toast("Location unavailable. You can still search or place the pin manually.");
                    statusText.setText("Location unavailable. Use search or tap the map.");
                    return;
                }
                latitude = fix.latitude;
                longitude = fix.longitude;
                accuracy = fix.accuracy;
                approximate = fix.approximate;
                locationSource = fix.source;
                mapController.setPicker(latitude, longitude);
                statusText.setText((approximate ? "Approximate location" : "Current location")
                        + " " + String.format(java.util.Locale.US, "%.6f, %.6f", latitude, longitude)
                        + " · accuracy " + Math.round(accuracy) + " m");
                reverseGeocode();
            }
            @Override public void onUnavailable(String reason) {
                toast("Location unavailable. You can still search or place the pin manually.");
                statusText.setText(reason == null ? "Location unavailable. Use search or tap the map." : reason);
            }
        });
    }

    private void reverseGeocode() {
        if (!MapGeoJson.valid(latitude, longitude)) return;
        runQuiet(() -> ApiClient.get(this).get(ApiClient.query("/geo/reverse",
                "latitude", latitude, "longitude", longitude)), data -> {
            JSONObject result = Json.object(data);
            if (Json.bool(result, "found")) applyGeocode(result, false);
        });
    }

    private void applyGeocode(JSONObject result, boolean movePin) {
        if (movePin) {
            double lat = MapGeoJson.number(result.opt("latitude"));
            double lng = MapGeoJson.number(result.opt("longitude"));
            if (MapGeoJson.valid(lat, lng)) {
                latitude = lat;
                longitude = lng;
                accuracy = 0f;
                locationSource = "manual";
                approximate = false;
                mapController.setPicker(lat, lng);
            }
        }
        JSONObject address = Json.object(result.opt("address"));
        fillIfEmpty(house, Json.str(address, "house_number"));
        fillIfEmpty(street, Json.str(address, "road"));
        fillIfEmpty(area, Json.str(address, "suburb", "neighbourhood"));
        fillIfEmpty(city, Json.str(address, "city", "town", "village"));
        fillIfEmpty(district, Json.str(address, "district"));
        fillIfEmpty(state, Json.str(address, "state"));
        fillIfEmpty(pincode, Json.str(address, "postcode"));
        String display = Json.str(result, "display_name");
        if (!display.isEmpty()) {
            statusText.setText(display + " · " + Json.str(result, "source", "openstreetmap"));
            fillIfEmpty(line1, display);
        }
    }

    private static void fillIfEmpty(EditText field, String value) {
        if (field.getText().toString().trim().isEmpty() && !value.isEmpty()) field.setText(value);
    }

    private void showManualHelp() {
        new AlertDialog.Builder(this).setTitle("Manual entry")
                .setMessage("Fill the fields below without using location. You can also tap the map to place "
                        + "the pin by hand. Addresses are never guessed — only coordinates you confirm are saved.")
                .setPositiveButton(com.balajibiryani.core.R.string.core_ok, null).show();
    }

    private void save() {
        if (!MapGeoJson.valid(latitude, longitude)) {
            showFriendlyError(AppError.friendly("Set a pin on the map or search for your area first."), null);
            return;
        }
        String line = line1.getText().toString().trim();
        if (line.isEmpty()) line = join(" ", house.getText().toString(), street.getText().toString(),
                area.getText().toString());
        if (line.isEmpty()) {
            showFriendlyError(AppError.friendly("Enter at least an address line."), null);
            return;
        }
        JSONObject body = new JSONObject();
        try {
            body.put("label", label.getText().toString().trim());
            body.put("line1", line);
            body.put("line2", line2.getText().toString().trim());
            body.put("landmark", landmark.getText().toString().trim());
            body.put("city", city.getText().toString().trim());
            body.put("pincode", pincode.getText().toString().trim());
            body.put("instructions", instructions.getText().toString().trim());
            body.put("is_default", defaultBox.isChecked());
            body.put("full_name", fullName.getText().toString().trim());
            body.put("house", house.getText().toString().trim());
            body.put("street", street.getText().toString().trim());
            body.put("area", area.getText().toString().trim());
            body.put("district", district.getText().toString().trim());
            body.put("state", state.getText().toString().trim());
            body.put("contact", contact.getText().toString().trim());
            body.put("latitude", latitude);
            body.put("longitude", longitude);
            if (accuracy > 0) body.put("accuracy_m", accuracy);
            body.put("location_source", locationSource);
            body.put("formatted_address", statusText.getText().toString().trim());
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not prepare the address."), null);
            return;
        }
        String endpoint = addressId.isEmpty() ? "/addresses" : "/addresses/" + addressId;
        runApi(() -> ApiClient.get(this).post(endpoint, body), result -> {
            JSONObject saved = Json.object(result);
            Intent out = new Intent();
            out.putExtra("item", saved.toString());
            out.putExtra("mode", pickMode ? "pick" : "manage");
            setResult(RESULT_OK, out);
            toast("Address saved.");
            finish();
        }, this::save);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != LOCATION_PERMISSION) return;
        boolean granted = grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED;
        if (granted) {
            useCurrentLocation();
        } else {
            boolean coarse = permissions.length > 1 && grantResults.length > 1
                    && grantResults[1] == PackageManager.PERMISSION_GRANTED;
            statusText.setText(coarse
                    ? "Approximate location only — move the pin to the exact spot."
                    : "Location permission denied. Search or tap the map to set the address.");
        }
    }

    @Override protected void onStart() { super.onStart(); if (mapController != null) mapController.onStart(); }
    @Override protected void onResume() { super.onResume(); if (mapController != null) mapController.onResume(); }
    @Override protected void onPause() { if (mapController != null) mapController.onPause(); super.onPause(); }
    @Override protected void onStop() { if (mapController != null) mapController.onStop(); super.onStop(); }
    @Override protected void onDestroy() { if (mapController != null) mapController.onDestroy(); super.onDestroy(); }
    @Override public void onLowMemory() { if (mapController != null) mapController.onLowMemory(); super.onLowMemory(); }
    @Override protected void onSaveInstanceState(Bundle state) {
        if (mapController != null) mapController.onSaveInstanceState(state);
        super.onSaveInstanceState(state);
    }
}
