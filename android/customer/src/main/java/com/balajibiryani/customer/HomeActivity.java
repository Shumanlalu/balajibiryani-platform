package com.balajibiryani.customer;

import android.graphics.Bitmap;
import android.os.Bundle;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.ImageLoader;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.SessionStore;
import com.balajibiryani.core.Ui;

import org.json.JSONObject;

/** Catalogue home: banners, search, categories and nearby restaurants. */
public final class HomeActivity extends ApiActivity {
    private LinearLayout bannerBox;
    private LinearLayout categoryBox;
    private LinearLayout restaurantBox;
    private EditText searchField;
    private Button cartButton;
    private String category = "";
    private boolean resumedOnce;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SessionStore session = new SessionStore(this);
        screen("Balaji Biryani", "Namaste, " + (session.getUserName().isEmpty() ? "friend" : session.getUserName()));

        searchField = Ui.edit(this, getString(R.string.hint_search), "", false, false);
        searchField.setOnEditorActionListener((v, actionId, event) -> {
            if (actionId == android.view.inputmethod.EditorInfo.IME_ACTION_SEARCH
                    || actionId == android.view.inputmethod.EditorInfo.IME_ACTION_DONE) {
                loadRestaurants();
                return true;
            }
            return false;
        });
        root.addView(searchField);

        HorizontalScrollView nav = new HorizontalScrollView(this);
        LinearLayout navRow = new LinearLayout(this);
        navRow.setOrientation(LinearLayout.HORIZONTAL);
        cartButton = Ui.button(this, getString(R.string.nav_cart), true);
        Button orders = Ui.button(this, getString(R.string.nav_orders), false);
        Button notifications = Ui.button(this, getString(R.string.nav_notifications), false);
        Button support = Ui.button(this, getString(R.string.nav_support), false);
        Button profile = Ui.button(this, getString(R.string.nav_profile), false);
        cartButton.setOnClickListener(v -> start(CartActivity.class));
        orders.setOnClickListener(v -> openList("/orders/mine", getString(R.string.nav_orders),
                "OrderDetailActivity", "id", "status"));
        notifications.setOnClickListener(v -> start(NotificationsActivity.class));
        support.setOnClickListener(v -> openSupportTickets());
        profile.setOnClickListener(v -> start(ProfileActivity.class));
        navRow.addView(cartButton);
        navRow.addView(orders);
        navRow.addView(notifications);
        navRow.addView(support);
        navRow.addView(profile);
        nav.addView(navRow);
        root.addView(nav);

        Ui.section(this, root, "Categories");
        categoryBox = new LinearLayout(this);
        categoryBox.setOrientation(LinearLayout.HORIZONTAL);
        HorizontalScrollView catScroll = new HorizontalScrollView(this);
        catScroll.addView(categoryBox);
        root.addView(catScroll);

        Ui.section(this, root, "Offers");
        bannerBox = new LinearLayout(this);
        bannerBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(bannerBox);

        Ui.section(this, root, "Restaurants near you");
        restaurantBox = new LinearLayout(this);
        restaurantBox.setOrientation(LinearLayout.VERTICAL);
        root.addView(restaurantBox);

        loadBanners();
        loadCategories();
        loadRestaurants();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (resumedOnce) {
            loadBanners();
            loadCategories();
            loadRestaurants();
        }
        resumedOnce = true;
    }

    private void openList(String endpoint, String title, String detail, String idKey, String endKey) {
        start(com.balajibiryani.core.ListScreen.class,
                "title", title, "endpoint", endpoint, "titleKey", "public_id",
                "subKey", "created_at", "endKey", endKey,
                "detailActivity", "com.balajibiryani.customer." + detail, "idKey", idKey);
    }

    private void openSupportTickets() {
        start(com.balajibiryani.core.ListScreen.class,
                "title", "Support tickets", "endpoint", "/support/tickets",
                "titleKey", "subject", "subKey", "status", "endKey", "status",
                "emptyText", "No tickets yet. We are happy to help.",
                "detailActivity", "com.balajibiryani.core.SupportTicketActivity",
                "detailExtras", "{\"endpoint\":\"/support/tickets/{id}\",\"title\":\"Ticket\"}",
                "fabLabel", "New ticket", "fabActivity", "com.balajibiryani.core.FormScreen",
                "fabExtras", "{\"title\":\"New support ticket\",\"endpoint\":\"/support/tickets\","
                        + "\"fieldsPreset\":\"ticket_new\",\"successMessage\":\"Ticket created.\"}");
    }

    private void loadBanners() {
        runQuiet(() -> ApiClient.get(this).get("/banners"), data -> {
            bannerBox.removeAllViews();
            for (JSONObject b : Json.objects(data)) {
                LinearLayout card = Ui.card(this);
                card.addView(Ui.text(this, Json.str(b, "title"), 16, true,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                String sub = Json.str(b, "subtitle");
                if (!sub.isEmpty()) card.addView(Ui.text(this, sub, 13, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
                String image = Json.str(b, "image_url");
                if (!image.isEmpty()) {
                    ImageView iv = new ImageView(this);
                    iv.setAdjustViewBounds(true);
                    iv.setMaxHeight(Ui.dp(this, 120));
                    iv.setScaleType(ImageView.ScaleType.CENTER_CROP);
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
                    lp.topMargin = Ui.dp(this, 8);
                    iv.setLayoutParams(lp);
                    card.addView(iv);
                    ImageLoader.get(this).load(iv, image);
                }
                bannerBox.addView(card);
            }
            if (bannerBox.getChildCount() == 0) {
                bannerBox.addView(Ui.text(this, "No offers right now - the food is still good.", 14, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            }
        });
    }

    private void loadCategories() {
        runQuiet(() -> ApiClient.get(this).get("/categories"), data -> {
            categoryBox.removeAllViews();
            Button all = Ui.button(this, "All", true);
            all.setOnClickListener(v -> { category = ""; loadRestaurants(); });
            categoryBox.addView(all);
            for (JSONObject c : Json.objects(data)) {
                final String value = Json.str(c, "name", "id");
                Button b = Ui.button(this, Json.str(c, "name", "Category"), false);
                b.setOnClickListener(v -> { category = value; loadRestaurants(); });
                categoryBox.addView(b);
            }
        });
    }

    private void loadRestaurants() {
        String path = "/restaurants" + ApiClient.query("query", searchField.getText().toString().trim(),
                "category", category, "limit", "30");
        runApi(() -> ApiClient.get(this).get(path), data -> {
            restaurantBox.removeAllViews();
            for (JSONObject r : Json.objects(data)) {
                LinearLayout card = Ui.card(this);
                final String id = Json.str(r, "id", "public_id");
                card.addView(Ui.text(this, Json.str(r, "name"), 17, true,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_ink)));
                String info = Json.str(r, "description", "city", "cuisine");
                if (!info.isEmpty()) card.addView(Ui.text(this, info, 13, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
                String rating = Json.str(r, "avg_rating");
                if (!rating.isEmpty()) Ui.addPair(this, card, "Rating", rating);
                if (!Json.bool(r, "is_open", "open")) {
                    card.addView(Ui.text(this, "Currently closed", 13, true,
                            getResources().getColor(com.balajibiryani.core.R.color.bb_red)));
                }
                card.setOnClickListener(v -> start(RestaurantActivity.class, "id", id,
                        "title", Json.str(r, "name")));
                restaurantBox.addView(card);
            }
            if (restaurantBox.getChildCount() == 0) {
                restaurantBox.addView(Ui.text(this, "No restaurants found. Try another search.", 15, false,
                        getResources().getColor(com.balajibiryani.core.R.color.bb_muted)));
            }
            showGuide(new String[]{
                    "Find your food|Type a dish or restaurant name and press search.",
                    "Pick a restaurant|Tap a card to see its menu and customisations.",
                    "Your basket|Cart, orders, support and profile are always one tap away."
            }, new View[]{searchField, restaurantBox, cartButton}, () -> {});
        }, this::loadRestaurants);
    }
}
