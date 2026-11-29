package com.balajibiryani.core;

import android.os.Bundle;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;

import org.json.JSONObject;

/** Support ticket detail with the server's message thread and a reply box. */
public final class SupportTicketActivity extends ApiActivity {
    private EditText reply;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        screen(extra("title").isEmpty() ? "Support ticket" : extra("title"), "Conversation with support");
        load();
    }

    private void load() {
        String id = extra("id");
        runApi(() -> new Object[]{
                        ApiClient.get(this).get("/support/tickets/" + id),
                        ApiClient.get(this).get("/support/tickets/" + id + "/messages")},
                parts -> render(Json.object(parts[0]), parts[1]), this::load);
    }

    private void render(JSONObject ticket, Object messages) {
        root.removeAllViews();
        LinearLayout card = Ui.card(this);
        Ui.addPair(this, card, "Ticket", Json.str(ticket, "ticket_no", "id"));
        Ui.addPair(this, card, "Subject", Json.str(ticket, "subject"));
        Ui.addPair(this, card, "Status", Json.title(Json.str(ticket, "status")));
        Ui.addPair(this, card, "Category", Json.title(Json.str(ticket, "category")));
        Ui.addPair(this, card, "Opened", Json.str(ticket, "created_at"));
        Ui.addPair(this, card, "Description", Json.str(ticket, "description"));
        root.addView(card);
        Ui.section(this, root, "Messages");
        for (JSONObject m : Json.objects(messages)) {
            LinearLayout line = Ui.card(this);
            line.addView(Ui.text(this, Json.bool(m, "is_staff") ? "Support" : "You", 13, true,
                    getResources().getColor(R.color.bb_orange_dark)));
            line.addView(Ui.text(this, Json.str(m, "message", "body"), 14, false,
                    getResources().getColor(R.color.bb_ink)));
            Ui.addPair(this, line, "When", Json.str(m, "created_at"));
            root.addView(line);
        }
        if (Json.objects(messages).isEmpty()) {
            root.addView(Ui.text(this, "No replies yet.", 14, false,
                    getResources().getColor(R.color.bb_muted)));
        }
        Ui.section(this, root, "Reply");
        reply = Ui.edit(this, "Write a reply", "", false, true);
        root.addView(reply);
        Button send = Ui.button(this, "Send reply", true);
        send.setOnClickListener(v -> {
            String text = reply.getText().toString().trim();
            if (text.isEmpty()) return;
            try {
                JSONObject body = new JSONObject();
                body.put("message", text);
                runApi(() -> ApiClient.get(this).post("/support/tickets/" + extra("id")
                        + "/messages", body), result -> load(), null);
            } catch (Exception e) {
                showFriendlyError(AppError.friendly("Could not send that reply."), null);
            }
        });
        root.addView(send);
    }
}
