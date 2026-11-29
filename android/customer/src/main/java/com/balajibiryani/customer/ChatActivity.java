package com.balajibiryani.customer;

import android.os.Bundle;
import android.os.Handler;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import com.balajibiryani.core.ApiActivity;
import com.balajibiryani.core.ApiClient;
import com.balajibiryani.core.AppError;
import com.balajibiryani.core.Json;
import com.balajibiryani.core.Ui;

import org.json.JSONArray;
import org.json.JSONObject;

/** Delivery-only chat. Polling stops with the activity; no background service. */
public final class ChatActivity extends ApiActivity {
    private JSONArray messages = new JSONArray();
    private EditText input;
    private ListView list;
    private final Handler handler = new Handler();
    private final Runnable poll = new Runnable() {
        @Override public void run() {
            load(true);
            handler.postDelayed(this, 5000L);
        }
    };

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LinearLayout main = new LinearLayout(this);
        main.setOrientation(LinearLayout.VERTICAL);
        main.setBackgroundResource(com.balajibiryani.core.R.color.bb_cream);
        TextView header = Ui.text(this, "Delivery chat", 21, true,
                getResources().getColor(com.balajibiryani.core.R.color.bb_ink));
        header.setPadding(Ui.dp(this, 16), Ui.dp(this, 16), Ui.dp(this, 16), Ui.dp(this, 8));
        main.addView(header);
        TextView hint = Ui.text(this, "Available only during active delivery", 13, false,
                getResources().getColor(com.balajibiryani.core.R.color.bb_muted));
        hint.setPadding(Ui.dp(this, 16), 0, Ui.dp(this, 16), Ui.dp(this, 8));
        main.addView(hint);
        list = new ListView(this);
        list.setAdapter(new Ui.JsonAdapter(this, messages, (row, item, position) -> {
            TextView title = row.findViewById(com.balajibiryani.core.R.id.core_row_title);
            TextView sub = row.findViewById(com.balajibiryani.core.R.id.core_row_sub);
            title.setText(Json.str(item, "body", "message"));
            sub.setText((Json.bool(item, "is_staff", "is_support") ? "Support" : "You")
                    + " - " + Json.str(item, "created_at"));
        }));
        main.addView(list, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1f));
        LinearLayout composer = new LinearLayout(this);
        composer.setOrientation(LinearLayout.HORIZONTAL);
        composer.setPadding(Ui.dp(this, 12), Ui.dp(this, 8), Ui.dp(this, 12), Ui.dp(this, 8));
        input = Ui.edit(this, "Type a message", "", false, false);
        composer.addView(input, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f));
        Button send = Ui.button(this, "Send", true);
        send.setOnClickListener(v -> send());
        composer.addView(send);
        main.addView(composer);
        setContentView(main);
        load(false);
    }

    @Override protected void onResume() {
        super.onResume();
        handler.postDelayed(poll, 5000L);
    }

    @Override protected void onPause() {
        handler.removeCallbacks(poll);
        super.onPause();
    }

    private void load(boolean quiet) {
        if (quiet) {
            runQuiet(() -> ApiClient.get(this).get("/orders/" + extra("id") + "/chat"), data -> {
                messages = Json.array(data);
                ((Ui.JsonAdapter) list.getAdapter()).notifyDataSetChanged();
            });
        } else {
            runApi(() -> ApiClient.get(this).get("/orders/" + extra("id") + "/chat"), data -> {
                messages = Json.array(data);
                ((Ui.JsonAdapter) list.getAdapter()).notifyDataSetChanged();
            }, () -> load(false));
        }
    }

    private void send() {
        String body = input.getText().toString().trim();
        if (body.isEmpty()) return;
        try {
            JSONObject payload = new JSONObject();
            payload.put("body", body);
            runApi(() -> ApiClient.get(this).post("/orders/" + extra("id") + "/chat", payload), data -> {
                input.setText("");
                load(false);
            }, null);
        } catch (Exception e) {
            showFriendlyError(AppError.friendly("Could not send that message."), null);
        }
    }
}
